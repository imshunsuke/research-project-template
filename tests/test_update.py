import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = {".copier-answers.yml", "tools/research_snapshot.py", "tests/test_research_snapshot.py"}
JOBS = {
    "configs/research-job.yaml", "tests/test_research_job.py",
    "tools/research_job/__init__.py", "tools/research_job/__main__.py",
    "tools/research_job/client.py", "tools/research_job/ssh.py",
    "tools/research_job/worker.py", "tools/research_job/example.py",
    "tools/research_job/example.cu",
}


def git(cwd, *args):
    return subprocess.check_output([
        "git", "-c", "user.name=Research", "-c", "user.email=research@example.invalid",
        "-c", "commit.gpgsign=false", *args,
    ], cwd=cwd, text=True).strip()


def commit(root):
    git(root, "add", "--all")
    git(root, "commit", "-qm", "Reviewed revision")
    return git(root, "rev-parse", "HEAD")


class UpdateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.source = root / "source"
        self.project = root / "existing 研究"
        self.source.mkdir()
        self.project.mkdir()
        for name in ("template", "bin"):
            shutil.copytree(ROOT / name, self.source / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        shutil.copy2(ROOT / "copier.yml", self.source / "copier.yml")
        git(self.source, "init", "-q", "-b", "main")
        self.origin = f"https://example.invalid/template/{root.name}.git"
        git(self.source, "remote", "add", "origin", self.origin)
        self.original = commit(self.source)
        git(self.project, "init", "-q", "-b", "review")
        for name in ("AGENTS.md", "scripts/setup.sh", "research/notes/existing.md", "tools/lint/private.py"):
            path = self.project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("project-owned\n")
        commit(self.project)

    def update(self, action, *extra, error=None):
        proc = subprocess.run(
            [self.source / "bin/research-update", action, self.project, *extra],
            cwd=self.source, check=False, capture_output=True, text=True,
        )
        if error:
            self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn(error, proc.stderr)
        else:
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return proc.stdout

    def test_attach_then_upgrade_only_three_files_preserving_unrelated_work(self):
        self.assertIn("unmanaged", self.update("status"))
        self.assertIn("Preview only", self.update("attach"))
        self.assertEqual(git(self.project, "status", "--porcelain"), "")
        self.update("attach", "--apply")
        before = commit(self.project)
        self.assertEqual(set(git(self.project, "diff", "--name-only", "HEAD^", "HEAD").splitlines()), FILES)
        answers = self.project / ".copier-answers.yml"
        self.assertIn(self.origin, answers.read_text())
        self.assertIn(self.original, answers.read_text())
        self.assertIn("artifacts", answers.read_text())
        self.assertNotIn("project_name", answers.read_text())
        self.assertIn("current", self.update("status"))
        self.update("attach", error="already attached")
        result = subprocess.run([self.source / "bin/research-init", self.project], check=False, text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("only uses artifact tracking", result.stderr)
        git(self.source, "checkout", "--quiet", "--detach", "HEAD")
        output = self.source / "template/tools/research_snapshot.py"
        output.write_text(output.read_text() + "\nREVISION = 2\n")
        (self.source / "template/not-for-existing.txt").write_text("full projects only\n")
        latest = commit(self.source)
        self.assertIn("upgrade", self.update("status"))
        self.assertIn("Preview only", self.update("update"))
        self.assertEqual(git(self.project, "status", "--porcelain"), "")
        self.update("update", "--apply")
        self.assertEqual(git(self.project, "rev-parse", "HEAD"), before)
        self.assertEqual((self.project / "tools/research_snapshot.py").read_bytes(), output.read_bytes())
        self.assertIn(latest, answers.read_text())
        self.assertFalse(answers.read_bytes().endswith(b"\n\n"))
        git(self.project, "diff", "--check")
        commit(self.project)
        self.assertEqual(set(git(self.project, "diff", "--name-only", before).splitlines()),
                         {".copier-answers.yml", "tools/research_snapshot.py"})
        self.assertIn("current", self.update("update", "--apply"))
        self.assertEqual(git(self.project, "status", "--porcelain"), "")

    def test_job_profile_only_adds_reviewed_files_and_survives_future_updates(self):
        original = git(self.project, "rev-parse", "HEAD")
        self.update("attach", "--jobs")
        self.assertEqual(git(self.project, "status", "--porcelain"), "")
        self.update("attach", "--jobs", "--apply")
        attached = commit(self.project)
        self.assertEqual(set(git(self.project, "diff", "--name-only", original).splitlines()), FILES | JOBS)
        self.assertIn("artifacts+jobs", self.update("status"))
        worker = self.source / "template/tools/research_job/worker.py"
        worker.write_text(worker.read_text() + "\nADDITIONAL = 1\n")
        (self.source / "template/configs/extra.yaml").write_text("private: project-only\n")
        commit(self.source)
        self.update("update", "--apply")
        commit(self.project)
        self.assertEqual(set(git(self.project, "diff", "--name-only", attached).splitlines()),
                         {".copier-answers.yml", "tools/research_job/worker.py"})
        self.assertIn("current", self.update("update", "--apply"))
        self.assertEqual(git(self.project, "status", "--porcelain"), "")

    def test_enable_jobs_on_an_already_current_artifact_checkout(self):
        self.update("attach", "--apply")
        original = commit(self.project)
        self.update("update", "--jobs", "--apply")
        commit(self.project)
        self.assertEqual(set(git(self.project, "diff", "--name-only", original).splitlines()),
                         {".copier-answers.yml"} | JOBS)
        self.assertIn("artifacts+jobs", self.update("status"))

    def test_job_opt_in_preserves_colliding_project_files(self):
        path = self.project / "configs/research-job.yaml"
        path.parent.mkdir()
        path.write_text("keep: original\n")
        commit(self.project)
        self.update("attach", "--jobs", "--apply", error="replace an existing file")
        self.assertEqual(path.read_text(), "keep: original\n")
        self.assertEqual(git(self.project, "status", "--porcelain"), "")

    def test_project_upgrade_keeps_custom_files_and_detects_conflicts_before_apply(self):
        config = self.source / "template/research.yaml"
        config.unlink()
        previous = commit(self.source)
        project = self.project.parent / "full"
        subprocess.run(
            ["uvx", "copier@9.19.2", "copy", "--quiet", "--defaults", "--vcs-ref", previous,
             "--data", "project_name=Example", self.source, project], check=True,
        )
        self.project = project
        git(project, "init", "-q", "-b", "review")
        answers = project / ".copier-answers.yml"
        answers.write_text(answers.read_text().replace(str(self.source), self.origin))
        readme = project / "README.md"
        readme.write_text("my customized README\n")
        commit(project)
        self.assertFalse((project / "research.yaml").exists())
        shutil.copyfile(ROOT / "template/research.yaml", config)
        new_file = self.source / "template/tools/new.txt"
        new_file.write_text("template change\n")
        latest = commit(self.source)
        self.update("update", "--apply")
        self.assertIn(latest, answers.read_text())
        self.assertEqual((project / "research.yaml").read_bytes(), config.read_bytes())
        self.assertEqual((project / "tools/new.txt").read_text(), "template change\n")
        self.assertEqual(readme.read_text(), "my customized README\n")
        (project / "tools/new.txt").write_text("project edit\n")
        commit(project)
        new_file.write_text("conflicting edit\n")
        commit(self.source)
        self.update("update", "--apply", error="conflict")
        self.assertIn(latest, answers.read_text())
        self.assertEqual((project / "tools/new.txt").read_text(), "project edit\n")
        self.assertEqual(git(project, "status", "--porcelain"), "")

    def test_refuse_dirty_main_unrelated_templates_and_collisions(self):
        self.update("update", error="no Copier answers")
        git(self.project, "branch", "-m", "main")
        self.update("attach", "--apply", error="review branch")
        git(self.project, "branch", "-m", "review")
        existing = self.project / "tools/research_snapshot.py"
        existing.write_text("keep me")
        self.update("attach", "--apply", error="clean")
        commit(self.project)
        self.update("attach", "--apply", error="existing file")
        self.assertEqual(existing.read_text(), "keep me")
        (self.project / ".copier-answers.yml").write_text(
            "_src_path: https://example.invalid/other/project.git\n_commit: abcdef1\n"
        )
        commit(self.project)
        self.update("update", "--apply", error="differs")
        self.assertEqual(git(self.project, "status", "--porcelain"), "")
        self.assertFalse((self.project / "tests").exists())

    def test_init_turns_a_named_ref_into_a_portable_commit_id(self):
        git(self.source, "tag", "v1.0.0")
        (self.source / "release.txt").write_text("next revision")
        target = commit(self.source)
        git(self.source, "branch", "reviewed", target)
        (self.source / "release.txt").write_text("unrelated")
        commit(self.source)
        dest = self.project.parent / "full"
        result = subprocess.run(
            [self.source / "bin/research-init", dest, "--no-git-init", "--vcs-ref", "reviewed"],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"_commit: {target}", (dest / ".copier-answers.yml").read_text().splitlines())

    def test_refuse_remote_default_branch_without_fetching(self):
        git(self.project, "branch", "-m", "team/trunk")
        git(self.project, "update-ref", "refs/remotes/upstream/team/trunk", "HEAD")
        git(self.project, "symbolic-ref", "refs/remotes/upstream/HEAD", "refs/remotes/upstream/team/trunk")
        self.update("attach", "--apply", error="review branch")
        self.assertEqual(git(self.project, "status", "--porcelain"), "")

    def test_respect_untracked_files_when_git_status_hides_them(self):
        git(self.project, "config", "status.showUntrackedFiles", "no")
        (self.project / "local-only.txt").write_text("work in progress")
        self.update("attach", "--apply", error="clean")
        self.assertFalse((self.project / ".copier-answers.yml").exists())

    def test_refuse_linked_destination(self):
        outside = self.source.parent / "outside"
        outside.mkdir()
        os.symlink(outside, self.project / "tests")
        commit(self.project)
        self.update("attach", "--apply", error="linked directory")
        self.assertEqual(list(outside.iterdir()), [])
