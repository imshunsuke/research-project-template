from pathlib import Path
import subprocess
import tempfile
import unittest

from tools.lint import check_visual_sources


VALID_TABLE_TEX = r"""\documentclass{article}
\usepackage{booktabs}
\begin{document}
\begin{table}
\caption{Results summary.}
\begin{tabular}{ll}
\toprule
A & B \\
\midrule
1 & 2 \\
\bottomrule
\end{tabular}
\end{table}
\end{document}
"""


class VisualSourcesTests(unittest.TestCase):
    def test_author_layout_is_not_a_data_table(self):
        preamble = r"\author{A {\begin{tabular}[t]{c}B\\C\end{tabular}}}"
        document = VALID_TABLE_TEX.replace(r"\begin{document}", preamble + "\n" + r"\begin{document}")
        self.assertEqual(check_visual_sources.tex_tables(document), check_visual_sources.tex_tables(VALID_TABLE_TEX))
        broken = document.replace(r"\midrule", "")
        lineno = check_visual_sources._first_missing_booktabs_lineno(broken)
        self.assertEqual(broken.splitlines()[lineno - 1], r"\begin{tabular}{ll}")
        self.assertTrue(check_visual_sources.tex_tables(r"\begin{tabular}{c}X\end{tabular}"))

    def test_side_by_side_tables_validate_each_inner_grid(self):
        grid = r"\begin{tabular}[b]{c}\toprule A\\\midrule B\\\bottomrule\end{tabular}"
        caption = r"\begin{minipage}{.45\textwidth}\caption{Result}\end{minipage}"
        layout = (
            r"\begin{table*}\begin{tabular}{cc}" + caption + " & " + caption
            + r"\\" + grid + " & " + grid + r"\end{tabular}\end{table*}"
        )
        self.assertEqual(check_visual_sources.tex_tables(layout), {grid: 2})
        self.assertFalse(check_visual_sources.missing_captions(layout))
        self.assertTrue(check_visual_sources.missing_captions(layout.replace(caption, "", 1)))
        title = r"\caption{Result}"
        merged = layout.replace(
            caption + " & " + caption, caption.replace(title, title * 2) + " & " + caption.replace(title, "")
        )
        self.assertTrue(check_visual_sources.missing_captions(merged))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            for first, second in (("missing", "ok"), ("ok", "missing")):
                with self.subTest(first=first, second=second):
                    grids = [grid if v == "ok" else grid.replace(r"\bottomrule", "") for v in (first, second)]
                    text = layout.replace(grid + " & " + grid, " & ".join(grids))
                    (root / "results.tex").write_text(text, encoding="utf-8")
                    failures = check_visual_sources.check(check_visual_sources.EMPTY_TREE, None, root=root)
                    self.assertEqual(len(failures), 1)
                    self.assertIn("use booktabs rules", failures[0])

    def test_ordinary_and_nested_tables_cannot_hide_misplaced_captions(self):
        grid = r"\begin{tabular}{c}A\end{tabular}"
        caption = r"\begin{minipage}{1cm}\caption{Title}\end{minipage}"
        misplaced = r"\begin{table}\begin{tabular}{cc}" + grid * 2 + caption * 2 + r"\end{tabular}\end{table}"
        self.assertTrue(check_visual_sources.missing_captions(misplaced))
        self.assertTrue(check_visual_sources.missing_captions(r"\begin{table}" + grid + r"\caption{Late}\end{table}"))
        self.assertTrue(check_visual_sources.tex_tables(r"\begin{document}\author{" + grid + "}"))

    def test_repository_all_passes(self):
        failures = check_visual_sources.check(check_visual_sources.EMPTY_TREE, None, check_all=True)
        self.assertEqual(failures, [])

    def test_requires_tex_source_for_pdf_and_exempts_literature_pdfs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            (root / "experiments/fig1.pdf").parent.mkdir(parents=True)
            (root / "experiments/fig1.pdf").write_bytes(b"%PDF-1.4\n")
            (root / "research/literature/paper.pdf").parent.mkdir(parents=True)
            (root / "research/literature/paper.pdf").write_bytes(b"%PDF-1.4\n")

            failures = check_visual_sources.check(check_visual_sources.EMPTY_TREE, None, root=root)
            self.assertEqual(len(failures), 1)
            self.assertIn("experiments/fig1.pdf:1: missing editable LaTeX source experiments/fig1.tex", failures[0])

            (root / "experiments/fig1.tex").write_text(VALID_TABLE_TEX, encoding="utf-8")
            self.assertEqual(
                check_visual_sources.check(check_visual_sources.EMPTY_TREE, None, root=root),
                [],
            )

    def test_rejects_missing_booktabs_and_markdown_tables(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            (root / "experiments").mkdir(parents=True)
            bad_tex = VALID_TABLE_TEX.replace("\\toprule\n", "")
            (root / "experiments/t1.tex").write_text(bad_tex, encoding="utf-8")
            (root / "experiments/t1.pdf").write_bytes(b"%PDF-1.4\n")
            (root / "experiments/note.md").write_text("| A | B |\n|---|---|\n| 1 | 2 |\n", encoding="utf-8")

            failures = check_visual_sources.check(check_visual_sources.EMPTY_TREE, None, root=root)
            joined = "\n".join(failures)
            self.assertRegex(joined, r"experiments/t1\.tex:\d+: use booktabs rules")
            self.assertIn("experiments/note.md:1: replace the Markdown table", joined)


if __name__ == "__main__":
    unittest.main()
