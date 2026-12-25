import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools.lint import check_directories
from tools.lint import check_markdown_approval
from tools.lint import git_paths


class DirectoryAndApprovalTests(unittest.TestCase):
    def test_repository_directories_pass(self):
        self.assertEqual(check_directories.check(), [])

    def test_research_archives_are_registered_and_visible_to_git(self):
        approved = check_directories.load_allowlist()
        for path in ("research/explorations", "research/reproductions"):
            with self.subTest(path=path):
                self.assertIn(path, approved)
                self.assertTrue((check_directories.ROOT / path).is_dir())
                self.assertTrue(
                    git_paths.paths("ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", path)
                )

    def test_only_root_tmp_is_ignored(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            shutil.copy2(check_directories.ROOT / ".gitignore", root)
            scratch = root / "tmp/run/output.json"
            scratch.parent.mkdir(parents=True)
            scratch.touch()
            ignored = subprocess.run(
                ["git", "-c", f"core.excludesFile={os.devnull}", "check-ignore",
                 "tmp/run/output.json", "src/tmp/data.json"],
                cwd=root,
                capture_output=True,
                text=True,
            )
            self.assertEqual(ignored.returncode, 0, msg=ignored.stderr)
            self.assertEqual(ignored.stdout.splitlines(), ["tmp/run/output.json"])
            self.assertEqual(check_directories.project_directories(root), set())

    def test_unapproved_directory_reports_allowlist_line_and_fix(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            (root / "tools/lint").mkdir(parents=True)
            (root / "tools/lint/allowed-directories.txt").write_text("tools\ntools/lint\n", encoding="utf-8")
            (root / "unexpected_dir").mkdir()

            errors = check_directories.check(root=root, allowlist_path=root / "tools/lint/allowed-directories.txt")
            self.assertEqual(len(errors), 1)
            self.assertIn("tools/lint/allowed-directories.txt:1: unapproved directory 'unexpected_dir'", errors[0])

    def test_local_artifact_trees_still_require_review_for_visible_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            (root / ".gitignore").write_text("*.pt\n*.parquet\n", encoding="utf-8")
            (root / "models").mkdir()
            (root / "models/weights.pt").touch()
            shard = root / "datasets/raw/run 1"
            shard.mkdir(parents=True)
            (shard / "part.parquet").touch()
            (root / "datasets/raw/manifest.json").touch()
            self.assertEqual(check_directories.project_directories(root), {"datasets", "datasets/raw"})

            (shard / "manifest.json").touch()
            self.assertIn("datasets/raw/run 1", check_directories.project_directories(root))
            subprocess.run(["git", "add", "datasets"], cwd=root, check=True)
            self.assertIn("datasets/raw/run 1", check_directories.project_directories(root))

    def test_markdown_approval_catches_unapproved_and_accepts_approved(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            note = root / "research/notes/new-note.md"
            note.parent.mkdir(parents=True)
            note.write_text("# Note\n", encoding="utf-8")
            subprocess.run(["git", "add", "research/notes/new-note.md"], cwd=root, check=True)

            errors = check_markdown_approval.check(staged=True, root=root)
            self.assertEqual(len(errors), 1)
            self.assertIn("research/notes/new-note.md:1: unapproved new Markdown path", errors[0])

            approval = root / ".git/info/approved-markdown-paths"
            approval.parent.mkdir(parents=True, exist_ok=True)
            approval.write_text("research/notes/new-note.md\n", encoding="utf-8")
            self.assertEqual(check_markdown_approval.check(staged=True, root=root), [])

    def _copy_markdown_checker(self, root):
        lint_dir = root / "tools/lint"
        lint_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(git_paths.__file__, lint_dir / "git_paths.py")
        shutil.copy2(check_markdown_approval.__file__, lint_dir / "check_markdown_approval.py")

    def test_markdown_approval_non_git_directory_exits_cleanly_without_traceback(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._copy_markdown_checker(root)
            (root / "README.md").write_text("# Note\n", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "git init"):
                check_markdown_approval.check(root=root)

            result = subprocess.run(
                [sys.executable, "tools/lint/check_markdown_approval.py"],
                cwd=root,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Traceback", result.stdout)
            self.assertNotIn("Traceback", result.stderr)
            self.assertIn("当前目录不是 Git 仓库", result.stderr)
            self.assertIn("需要先运行 git init，或者从模板初始化项目", result.stderr)
            self.assertIn("当前检查因此没有继续执行", result.stderr)

    def test_markdown_approval_preserves_real_git_errors(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            self._copy_markdown_checker(root)

            env = dict(
                os.environ,
                CI_MERGE_REQUEST_DIFF_BASE_SHA="0000000000000000000000000000000000000000",
                CI_COMMIT_SHA="0000000000000000000000000000000000000000",
            )
            bad_rev = subprocess.run(
                [sys.executable, "tools/lint/check_markdown_approval.py", "--merge-request"],
                cwd=root,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(bad_rev.returncode, 0)
            self.assertNotIn("当前目录不是 Git 仓库", bad_rev.stderr)
            self.assertNotIn("当前检查因此没有继续执行", bad_rev.stderr)
            self.assertIn("bad object", bad_rev.stderr)

            (root / ".git/HEAD").write_text("corrupt\n", encoding="utf-8")
            corrupt = subprocess.run(
                [sys.executable, "tools/lint/check_markdown_approval.py"],
                cwd=root,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(corrupt.returncode, 0)
            self.assertNotIn("当前目录不是 Git 仓库", corrupt.stderr)
            self.assertNotIn("当前检查因此没有继续执行", corrupt.stderr)


if __name__ == "__main__":
    unittest.main()
