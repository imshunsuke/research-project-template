from pathlib import Path
import subprocess
import tempfile
import unittest

from tools.lint import check_directories
from tools.lint import check_markdown_approval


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


if __name__ == "__main__":
    unittest.main()
