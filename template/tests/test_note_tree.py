from contextlib import redirect_stdout
import io
from pathlib import Path
import subprocess
import tempfile
import unittest

from tools.lint import check_note_tree


class NoteTreeTests(unittest.TestCase):
    def test_repository_note_tree_passes(self):
        out = io.StringIO()
        with redirect_stdout(out):
            check_note_tree.check(staged=False)
        self.assertIn("OK:", out.getvalue())

    def test_note_tree_enforces_hierarchy_depth_and_local_links(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            (root / "1 Root.md").write_text("[[1.1 Child]]\n", encoding="utf-8")
            (root / "1.1 Child.md").write_text("[[1 Root]]\n", encoding="utf-8")
            (root / "README.md").write_text("[Root](1%20Root.md)\n", encoding="utf-8")
            subprocess.run(["git", "add", "1 Root.md", "1.1 Child.md", "README.md"], cwd=root, check=True)
            with redirect_stdout(io.StringIO()):
                check_note_tree.check(staged=False, root=root)

            (root / "1.1.1.1 Deep.md").write_text("[[1.1 Child]]\n", encoding="utf-8")
            subprocess.run(["git", "add", "1.1.1.1 Deep.md"], cwd=root, check=True)
            with self.assertRaisesRegex(ValueError, r"1\.1\.1\.1 Deep\.md:1:.*maximum of 3 levels"):
                check_note_tree.check(staged=False, root=root)
            (root / "1.1.1.1 Deep.md").unlink()
            subprocess.run(["git", "rm", "-q", "1.1.1.1 Deep.md"], cwd=root, check=True)

            (root / "README.md").write_text("[Missing](does-not-exist.md)\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, r"README\.md:1: broken local link"):
                check_note_tree.check(staged=False, root=root)

    def test_empty_project_without_numbered_notes_passes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            (root / "README.md").write_text("# Empty project\n", encoding="utf-8")
            subprocess.run(["git", "add", "README.md"], cwd=root, check=True)
            with redirect_stdout(io.StringIO()):
                check_note_tree.check(staged=False, root=root)

    def test_literature_index_requires_descending_dates_and_unique_urls(self):
        ordered = (
            "# 文献索引\n\n## 论文\n\n"
            "- Ada et al. (2026-11-12). [Later](https://arxiv.org/html/1)\n"
            "- Bo et al. (2026-11-12). [Same day](https://arxiv.org/html/2)\n"
            "- Cy et al. (2024-09-13). [Earlier](https://arxiv.org/html/3)\n\n"
            "## 文章\n\n"
            "- Dee (2026-12-04). [New](https://example.com/a)\n"
            "- Ed (2026-11-27). [Old](https://example.com/b)\n"
        )
        self.assertEqual(check_note_tree.check_literature(ordered), [])

        inverted = ordered.replace(
            "- Cy et al. (2024-09-13). [Earlier](https://arxiv.org/html/3)\n",
            "- Cy et al. (2026-12-01). [Out of order](https://arxiv.org/html/3)\n",
        )
        errors = check_note_tree.check_literature(inverted)
        self.assertEqual(len(errors), 1)
        self.assertRegex(errors[0], r"research/literature/README\.md:7:.*descending date order")

        duplicated = ordered.replace("https://example.com/b", "https://example.com/a")
        dup_errors = check_note_tree.check_literature(duplicated)
        self.assertEqual(len(dup_errors), 1)
        self.assertIn("duplicate source URL", dup_errors[0])

    def test_bibliography_headings_forbidden_in_research_notes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            (root / "1 Root.md").write_text("# Root\n", encoding="utf-8")
            note = root / "research/notes/demo.md"
            note.parent.mkdir(parents=True)
            note.write_text("# Demo\n\n## References\n", encoding="utf-8")
            subprocess.run(["git", "add", "1 Root.md", "research/notes/demo.md"], cwd=root, check=True)
            with self.assertRaisesRegex(ValueError, r"research/notes/demo\.md:3: bibliography heading"):
                check_note_tree.check(staged=False, root=root)


if __name__ == "__main__":
    unittest.main()
