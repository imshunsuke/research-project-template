from pathlib import Path
import shutil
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
            source = Path(__file__).resolve().parents[1] / "tools/lint"
            shutil.copytree(source, root / "tools/lint", ignore=shutil.ignore_patterns("__pycache__"))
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

    def test_html_links_ignore_examples_and_comments_and_parse_attributes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "README.md").write_text(
                '`<img src="inline.svg">`\n'
                '~~~html\n<img src="example.svg">\n~~~\n'
                '<!--\n<img src="draft.svg">\n-->\n'
                '<picture>\n    <IMG alt="the src=sample.svg attribute"\n'
                '         SRC="a&amp;b.svg?raw=1#plot">\n</picture>\n'
                '<a href="README.md">Home</a>\n\n    <img src="indented-example.svg">\n',
                encoding="utf-8",
            )
            (root / "a&b.svg").touch()
            self.assertEqual(check_links.check_files(root, {"README.md", "a&b.svg"}), ([], 2))
            (root / "a&b.svg").unlink()
            errors, _ = check_links.check_files(root, {"README.md"})
            self.assertEqual(len(errors), 1)
            self.assertIn("README.md:9: broken image link 'a&b.svg?raw=1#plot'", errors[0])

    def test_reference_image_requires_a_file_even_if_the_directory_exists(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "README.md").write_text(
                "[Browse](figures/)\n![Graph][chart]\n\n[chart]: figures/\n", encoding="utf-8",
            )
            errors, checked = check_links.check_files(root, {"README.md", "figures/image.svg"}, snapshot=True)
            self.assertEqual(checked, 2)
            self.assertEqual(len(errors), 1)
            self.assertIn("README.md:2: broken image link", errors[0])

    def test_local_only_attachment_is_visible_in_the_worktree_but_not_in_a_snapshot(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "README.md").write_text("[Local data](sample.csv)", encoding="utf-8")
            (root / "sample.csv").touch()
            self.assertEqual(check_links.check_files(root, {"README.md"}), ([], 1))
            errors, _ = check_links.check_files(root, {"README.md"}, snapshot=True)
            self.assertIn("broken attachment link", errors[0])


if __name__ == "__main__":
    unittest.main()
