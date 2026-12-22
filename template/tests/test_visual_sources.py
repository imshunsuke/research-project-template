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
