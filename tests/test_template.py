import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest

from template.tools.lint import check_links


ROOT = Path(__file__).resolve().parents[1]
INIT = ROOT / "scripts/init_project.sh"
WORKFLOW = ROOT / ".github/workflows/check.yml"
CHECK_SCRIPT = ROOT / "scripts/check.sh"
NOT_GIT_LINES = (
    "当前目录不是 Git 仓库",
    "需要先运行 git init，或者从模板初始化项目",
    "当前检查因此没有继续执行",
)


def run(cmd, cwd=None, env=None):
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)


class TemplateInitTests(unittest.TestCase):
    def test_portable_template_origin_does_not_copy_credentials_or_git_rewrites(self):
        portable = runpy.run_path(str(ROOT / "bin/research-init"))["portable_source"]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            answers = root / ".copier-answers.yml"
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "config", "url.https://token@example.org/.insteadOf",
                            "https://example.org/"], cwd=root, check=True)
            for origin, expected in (
                ("https://example.org/team/repo.git", "https://example.org/team/repo.git"),
                ("git@example.org:team/repo.git", "git@example.org:team/repo.git"),
                ("ssh://git@example.org/team/repo.git", "git@example.org:team/repo.git"),
                ("https://token@example.org/team/repo.git", "local"),
                ("/local/repo", "local"),
            ):
                with self.subTest(origin=origin):
                    subprocess.run(["git", "config", "remote.origin.url", origin], cwd=root, check=True)
                    answers.write_text('_src_path: "local"\n', encoding="utf-8")
                    portable(root, root)
                    self.assertEqual(json.loads(answers.read_text().split(": ", 1)[1]), expected)

    def test_copier_sources_preserve_executable_modes_on_update(self):
        for name in (".githooks/pre-commit.jinja", "scripts/check.sh.jinja", "scripts/setup.sh.jinja"):
            self.assertTrue((ROOT / "template" / name).stat().st_mode & 0o100, name)

    def test_source_documentation_links_before_rendering(self):
        errors, checked = check_links.check(root=ROOT)
        self.assertEqual(errors, [])
        self.assertGreater(checked, 0)

    def test_empty_directory_initialization_succeeds(self):
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / "empty-project"
            result = run(
                [str(INIT), str(dest), "--name", "Empty Research Project", "--slug", "empty-research-project"],
                cwd=ROOT,
            )
            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
            for relative in (
                "README.md",
                "README.en.md",
                "AGENTS.md",
                "docs/handoff.json",
                ".agents/environment.json",
                ".cursor/environment.json",
                "uv.lock",
                "tools/artifacts.py",
                "tools/research_job/worker.py",
                "tools/research_job/example.cu",
                "configs/research-job.yaml",
                "tests/test_research_job.py",
                "docs/README.md",
                "benchmarks",
                "examples",
                "publications/figures",
                "scripts/check.sh",
                "tests",
                ".github/workflows/check.yml",
                "obsidian.yaml",
                ".obsidian/app.json",
                "research/notes",
                "research/literature/README.md",
                "research/explorations",
                "research/reproductions",
                "tmp",
            ):
                self.assertTrue((dest / relative).exists(), msg=relative)
            self.assertEqual(run(["git", "ls-files", "uv.lock"], cwd=dest).stdout.strip(), "uv.lock")
            self.assertEqual(run(["git", "status", "--porcelain"], cwd=dest).stdout, "")
            tracked = run(["git", "ls-files", "--", "research", "tmp", "benchmarks", "examples"], cwd=dest)
            self.assertEqual(tracked.returncode, 0, msg=tracked.stderr)
            paths = tracked.stdout.splitlines()
            for archive in ("research/explorations/", "research/reproductions/", "benchmarks/", "examples/"):
                self.assertTrue(any(path.startswith(archive) for path in paths), msg=archive)
            self.assertFalse(any(path.startswith("tmp/") for path in paths), msg=paths)
            self.assertEqual(
                [name for name in paths if name.startswith("research/literature/")],
                ["research/literature/README.md"],
            )
            for readme in ("README.md", "README.en.md", "AGENTS.md"):
                self.assertIn("docs/README.md", (dest / readme).read_text(encoding="utf-8"))
            guide = (dest / "docs/README.md").read_text(encoding="utf-8")
            for heading, readme in (
                ("论文贡献与证据", "README.md"),
                ("Paper contributions and evidence", "README.en.md"),
            ):
                section = guide.split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0]
                for kind in ("Benchmark Paper", "Method Paper", "Model Paper", "System Paper", "Empirical Study"):
                    self.assertEqual(section.count(f"### {kind}"), 1)
                    prompts = section.split(f"### {kind}", 1)[1].split("### ", 1)[0]
                    self.assertIn("？" if readme == "README.md" else "?", prompts)
                    self.assertEqual(prompts.count("\n- "), 2)
                anchor = heading.lower().replace(" ", "-")
                self.assertIn(f"docs/README.md#{anchor}", (dest / readme).read_text(encoding="utf-8"))
                for note in ("1 Empty Research Project.md", "experiments/1.2 Experiments.md"):
                    self.assertIn(heading, (dest / note).read_text(encoding="utf-8"))

            for directory in ("benchmarks", "examples", "publications/figures"):
                self.assertIn(f"](../{directory}/)", guide)
            self.assertFalse((dest / "figures").exists())
            allowed = (dest / "tools/lint/allowed-directories.txt").read_text(encoding="utf-8").splitlines()
            self.assertIn("publications/figures", allowed)
            self.assertNotIn("figures", allowed)
            self.assertFalse((dest / "notes").exists())
            self.assertFalse((dest / "literature").exists())
            self.assertTrue((dest / ".git").exists())
            self.assertIn("[English](README.en.md)", (dest / "README.md").read_text(encoding="utf-8"))
            self.assertIn("[中文](README.md)", (dest / "README.en.md").read_text(encoding="utf-8"))

    def test_research_acceptance_in_generated_project(self):
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / "paper"
            result = run([str(INIT), str(dest)], cwd=ROOT)
            self.assertEqual(result.returncode, 0, result.stderr)
            config = dest / "research.yaml"
            self.assertIn("contributions: []", config.read_text(encoding="utf-8"))
            config.write_text("contributions: [benchmark, empirical]\n", encoding="utf-8")
            plan = run(["make", "research-plan"], cwd=dest)
            self.assertEqual(plan.returncode, 0, plan.stderr)
            self.assertIn("evidence.leakage", plan.stdout)
            self.assertIn("evidence.robustness", plan.stdout)
            self.assertNotIn("evidence.recipe", plan.stdout)
            for target in ("research-check", "check"):
                result = run(["make", target], cwd=dest)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("unmet criteria", result.stderr)
            self.assertIn("tools.lint.check_research", (dest / ".gitlab-ci.yml").read_text(encoding="utf-8"))

    def test_force_in_nonempty_directory_leaves_existing_files_untracked(self):
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / "existing"
            dest.mkdir()
            data = dest / "unrelated.csv"
            data.write_bytes(b"sample,score\n1,42\n")
            result = run([str(INIT), str(dest), "--force"], cwd=ROOT)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue((dest / ".git").is_dir())
            self.assertTrue((dest / "README.md").is_file())
            self.assertEqual(data.read_bytes(), b"sample,score\n1,42\n")
            self.assertNotEqual(run(["git", "rev-parse", "--verify", "HEAD"], cwd=dest).returncode, 0)
            self.assertEqual(subprocess.check_output(["git", "ls-files"], cwd=dest), b"")
            self.assertIn("Skipped initial commit", result.stdout)

    def test_initialization_preserves_unborn_index_even_with_empty_worktree(self):
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp)
            subprocess.run(["git", "init", "-q"], cwd=dest, check=True)
            data = dest / "unrelated.csv"
            data.write_bytes(b"staged only\n")
            subprocess.run(["git", "add", "--", data.name], cwd=dest, check=True)
            data.unlink()
            index = ["git", "ls-files", "--stage", "-z"]
            before = subprocess.check_output(index, cwd=dest)
            result = run([str(INIT), str(dest)], cwd=ROOT)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertNotEqual(run(["git", "rev-parse", "--verify", "HEAD"], cwd=dest).returncode, 0)
            self.assertEqual(subprocess.check_output(index, cwd=dest), before)
            self.assertFalse(data.exists())

    def test_models_directory_is_optional_and_preapproved(self):
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / "optional-models"
            init = run([str(INIT), str(dest)], cwd=ROOT)
            self.assertEqual(init.returncode, 0, msg=init.stdout + init.stderr)
            models = dest / "models"
            self.assertFalse(models.exists())
            self.assertIn("`models/`", (dest / "docs/README.md").read_text(encoding="utf-8"))
            allowlist = (dest / "tools/lint/allowed-directories.txt").read_text(encoding="utf-8")
            self.assertIn("models", allowlist.splitlines())
            models.mkdir()
            (models / "baseline.yaml").write_text("revision: v1\n", encoding="utf-8")
            check = run(["python3", "tools/lint/check_directories.py"], cwd=dest)
            self.assertEqual(check.returncode, 0, msg=check.stdout + check.stderr)

    def test_partial_copier_output_is_discarded(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            dest = root / "partial"
            copier = root / "uvx"
            copier.write_text(
                '#!/bin/sh\nset -e\nfor target do :; done\nmkdir -p "$target"\n'
                'touch "$target/.copier-answers.yml"\nexit 42\n',
                encoding="utf-8",
            )
            copier.chmod(0o755)
            env = dict(os.environ, PATH=str(root) + os.pathsep + os.environ["PATH"])
            result = run([str(INIT), str(dest)], cwd=ROOT, env=env)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("copier copy failed with exit code 42", result.stderr)
            self.assertEqual(list(root.iterdir()), [copier])

    def test_failed_lock_leaves_fresh_destination_ready_for_retry(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            uv = root / "uv"
            uv.write_text("#!/bin/sh\necho 'simulated lock failure' >&2\nexit 42\n", encoding="utf-8")
            uv.chmod(0o755)
            env = dict(os.environ, PATH=str(root) + os.pathsep + os.environ["PATH"])
            for kind in ("new", "empty", "repo"):
                with self.subTest(kind=kind):
                    dest = root / kind
                    if kind == "empty":
                        dest.mkdir()
                    elif kind == "repo":
                        subprocess.run(["git", "init", "-q", str(dest)], check=True)
                        subprocess.run(["git", "config", "test.keep", "yes"], cwd=dest, check=True)
                    failed = run([str(INIT), str(dest), "--name", "First Attempt"], cwd=ROOT, env=env)
                    self.assertNotEqual(failed.returncode, 0)
                    self.assertIn("simulated lock failure", failed.stderr)
                    if kind == "new":
                        self.assertFalse(dest.exists())
                    else:
                        self.assertEqual(list(dest.iterdir()), [dest / ".git"] if kind == "repo" else [])

                    retry = run([str(INIT), str(dest), "--name", "Retry Project"], cwd=ROOT)
                    self.assertEqual(retry.returncode, 0, retry.stdout + retry.stderr)
                    self.assertTrue((dest / "src/retry_project/config.py").is_file())
                    self.assertFalse((dest / "src/first_attempt").exists())
                    self.assertEqual(run(["git", "show", "HEAD:uv.lock"], cwd=dest).returncode, 0)
                    self.assertEqual(run(["git", "status", "--porcelain"], cwd=dest).stdout, "")
                    if kind == "repo":
                        self.assertEqual(run(["git", "config", "test.keep"], cwd=dest).stdout.strip(), "yes")

    def test_init_rerun_does_not_overwrite_existing_files(self):
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / "rerun-project"
            first = run(
                [str(INIT), str(dest), "--name", "Rerun Project", "--slug", "rerun-project"],
                cwd=ROOT,
            )
            self.assertEqual(first.returncode, 0, msg=first.stdout + first.stderr)
            marker = dest / "README.md"
            original = marker.read_text(encoding="utf-8")
            marker.write_text(original + "\nUSER KEEP\n", encoding="utf-8")
            custom = dest / "research/notes/custom.md"
            custom.write_text("# Custom note\n", encoding="utf-8")
            second = run(
                [str(INIT), str(dest), "--name", "Rerun Project", "--slug", "rerun-project"],
                cwd=ROOT,
            )
            self.assertEqual(second.returncode, 0, msg=second.stdout + second.stderr)
            self.assertIn("USER KEEP", marker.read_text(encoding="utf-8"))
            self.assertEqual(custom.read_text(encoding="utf-8"), "# Custom note\n")

    def test_non_git_directory_reports_clear_message(self):
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / "nongit-project"
            init = run(
                [
                    str(INIT),
                    str(dest),
                    "--name",
                    "No Git Project",
                    "--slug",
                    "no-git-project",
                    "--no-git-init",
                ],
                cwd=ROOT,
            )
            self.assertEqual(init.returncode, 0, msg=init.stdout + init.stderr)
            self.assertFalse((dest / ".git").exists())
            for line in NOT_GIT_LINES:
                self.assertIn(line, init.stdout)
            checkers = (
                ["python3", "tools/lint/check_note_tree.py"],
                ["python3", "tools/lint/check_links.py"],
                ["python3", "tools/lint/check_directories.py"],
                ["python3", "tools/lint/check_visual_sources.py", "--all"],
                ["python3", "tools/lint/check_architecture.py"],
                ["python3", "tools/lint/check_markdown_approval.py"],
                ["bash", "scripts/check.sh", "--lint"],
            )
            for cmd in checkers:
                result = run(cmd, cwd=dest)
                combined = result.stdout + result.stderr
                self.assertNotEqual(result.returncode, 0, msg=cmd)
                self.assertNotIn("Traceback", combined)
                self.assertNotIn("fatal: not a git repository", combined)
                for line in NOT_GIT_LINES:
                    self.assertIn(line, combined, msg=f"{cmd}: {combined}")


class TemplateLinkAndNoteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._temp = tempfile.TemporaryDirectory()
        cls.project = Path(cls._temp.name) / "link-project"
        result = run(
            [str(INIT), str(cls.project), "--name", "Link Project", "--slug", "link-project"],
            cwd=ROOT,
        )
        if result.returncode != 0:
            raise RuntimeError(result.stdout + result.stderr)

    @classmethod
    def tearDownClass(cls):
        cls._temp.cleanup()

    def _write(self, relative, content):
        path = self.project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_valid_markdown_link_passes(self):
        readme = self.project / "docs/README.md"
        original = readme.read_text(encoding="utf-8")
        try:
            readme.write_text(original + "\n[Literature](../research/literature/README.md)\n", encoding="utf-8")
            result = run(["python3", "tools/lint/check_links.py"], cwd=self.project)
            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
            self.assertIn("OK:", result.stdout)
        finally:
            readme.write_text(original, encoding="utf-8")

    def test_broken_markdown_link_fails(self):
        readme = self.project / "docs/README.md"
        original = readme.read_text(encoding="utf-8")
        try:
            readme.write_text(original + "\n[Missing](missing-note.md)\n", encoding="utf-8")
            result = run(["python3", "tools/lint/check_links.py"], cwd=self.project)
            combined = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("docs/README.md:", combined)
            self.assertIn("broken Markdown link", combined)
            self.assertIn("fix the link path", combined)
        finally:
            readme.write_text(original, encoding="utf-8")

    def test_valid_image_link_passes(self):
        image = self.project / "publications/figures/ok.png"
        image.write_bytes(
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x00\x03\x00\x01"
            b"\x00\x05\xfe\xd4\xef\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        readme = self.project / "docs/README.md"
        original = readme.read_text(encoding="utf-8")
        try:
            readme.write_text(original + "\n![ok](../publications/figures/ok.png)\n", encoding="utf-8")
            result = run(["python3", "tools/lint/check_links.py"], cwd=self.project)
            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        finally:
            readme.write_text(original, encoding="utf-8")
            if image.exists():
                image.unlink()

    def test_broken_image_link_fails(self):
        readme = self.project / "docs/README.md"
        original = readme.read_text(encoding="utf-8")
        try:
            readme.write_text(original + "\n![missing](../publications/figures/missing.png)\n", encoding="utf-8")
            result = run(["python3", "tools/lint/check_links.py"], cwd=self.project)
            combined = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("docs/README.md:", combined)
            self.assertIn("broken image link", combined)
            self.assertIn("fix the image path", combined)
        finally:
            readme.write_text(original, encoding="utf-8")

    def test_literature_and_note_errors_include_file_line_and_fix(self):
        literature = self.project / "research/literature/README.md"
        original_literature = literature.read_text(encoding="utf-8")
        note = self.project / "research/notes/bad-note.md"
        try:
            literature.write_text(original_literature + "\nnot a literature entry\n", encoding="utf-8")
            literature_result = run(["python3", "tools/lint/check_note_tree.py"], cwd=self.project)
            literature_output = literature_result.stdout + literature_result.stderr
            self.assertNotEqual(literature_result.returncode, 0)
            self.assertRegex(literature_output, r"research/literature/README\.md:\d+:")
            self.assertIn("invalid literature entry format", literature_output)
            self.assertIn("use '- Author (YYYY-MM-DD). [Title](https://example.org)'", literature_output)

            literature.write_text(original_literature, encoding="utf-8")
            note.write_text("# Bad\n\n## References\n", encoding="utf-8")
            note_result = run(["python3", "tools/lint/check_note_tree.py"], cwd=self.project)
            note_output = note_result.stdout + note_result.stderr
            self.assertNotEqual(note_result.returncode, 0)
            self.assertIn("research/notes/bad-note.md:3:", note_output)
            self.assertIn("bibliography heading is not allowed in notes", note_output)
            self.assertIn("move references to research/literature/README.md", note_output)
        finally:
            literature.write_text(original_literature, encoding="utf-8")
            if note.exists():
                note.unlink()

    def test_github_actions_commands_match_local_entry(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        check_script = CHECK_SCRIPT.read_text(encoding="utf-8")
        generated_workflow = (ROOT / "template/.github/workflows/check.yml.jinja").read_text(encoding="utf-8")
        generated_makefile = (ROOT / "template/Makefile.jinja").read_text(encoding="utf-8")
        generated_check = (ROOT / "template/scripts/check.sh.jinja").read_text(encoding="utf-8")
        self.assertIn("bash scripts/check.sh", workflow)
        self.assertIn("uv python install 3.12", workflow)
        self.assertIn("unittest discover -s tests", check_script)
        self.assertIn("init_project.sh", check_script)
        self.assertIn("bash scripts/setup.sh", generated_workflow)
        self.assertIn("git clone --no-local", check_script)
        self.assertIn("bash scripts/check.sh", generated_makefile)
        for command in (
            "check_directories.py",
            "check_links.py",
            "check_note_tree.py",
            "check_visual_sources.py",
            "unittest discover -s tests",
        ):
            self.assertIn(command, generated_check)


if __name__ == "__main__":
    unittest.main()
