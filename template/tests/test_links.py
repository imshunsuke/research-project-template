from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tools.lint import check_links


class LinkCheckTests(unittest.TestCase):
    def test_repository_links_pass(self):
        errors, checked = check_links.check()
        self.assertEqual(errors, [])
        self.assertGreaterEqual(checked, 0)

    def test_valid_and_broken_markdown_and_image_links(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            (root / "docs").mkdir()
            (root / "publications/figures").mkdir(parents=True)
            (root / "research/notes").mkdir(parents=True)
            (root / "research/notes/README.md").write_text("# Notes\n", encoding="utf-8")
            (root / "docs/README.md").write_text("[Notes](../research/notes/README.md)\n", encoding="utf-8")
            errors, checked = check_links.check(root=root)
            self.assertEqual(errors, [])
            self.assertGreaterEqual(checked, 1)

            (root / "docs/README.md").write_text("[Missing](missing.md)\n", encoding="utf-8")
            broken_md, _ = check_links.check(root=root)
            self.assertEqual(len(broken_md), 1)
            self.assertIn("docs/README.md:1: broken Markdown link", broken_md[0])

            (root / "publications/figures/ok.png").write_bytes(b"png")
            (root / "docs/README.md").write_text("![ok](../publications/figures/ok.png)\n", encoding="utf-8")
            image_ok, _ = check_links.check(root=root)
            self.assertEqual(image_ok, [])

            (root / "docs/README.md").write_text("![missing](../publications/figures/missing.png)\n", encoding="utf-8")
            broken_image, _ = check_links.check(root=root)
            self.assertEqual(len(broken_image), 1)
            self.assertIn("docs/README.md:1: broken image link", broken_image[0])
            self.assertIn("fix the image path", broken_image[0])

    def test_non_git_directory_reports_required_message(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "tools/lint").mkdir(parents=True)
            source = Path(__file__).resolve().parents[1] / "tools/lint"
            for name in ("git_paths.py", "check_note_tree.py", "check_links.py"):
                (root / "tools/lint" / name).write_text((source / name).read_text(encoding="utf-8"), encoding="utf-8")
            (root / "README.md").write_text("# Demo\n", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "tools/lint/check_links.py"],
                cwd=root,
                capture_output=True,
                text=True,
            )
            combined = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Traceback", combined)
            self.assertIn("当前目录不是 Git 仓库", combined)
            self.assertIn("需要先运行 git init，或者从模板初始化项目", combined)
            self.assertIn("当前检查因此没有继续执行", combined)


if __name__ == "__main__":
    unittest.main()
