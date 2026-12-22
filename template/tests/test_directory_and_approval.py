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
            self.assertIn("not a Git repository", result.stderr)
            self.assertIn("git init", result.stderr)
            self.assertIn("--no-git-init", result.stderr)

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
            self.assertNotIn("current directory is not a Git repository", bad_rev.stderr)
            self.assertNotIn("--no-git-init", bad_rev.stderr)
            self.assertIn("bad object", bad_rev.stderr)

            (root / ".git/HEAD").write_text("corrupt\n", encoding="utf-8")
            corrupt = subprocess.run(
                [sys.executable, "tools/lint/check_markdown_approval.py"],
                cwd=root,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(corrupt.returncode, 0)
            self.assertNotIn("current directory is not a Git repository", corrupt.stderr)
            self.assertNotIn("--no-git-init", corrupt.stderr)


if __name__ == "__main__":
    unittest.main()
