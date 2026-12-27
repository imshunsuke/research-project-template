from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class GeneratedReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name) / "private"
        self.output = Path(temp.name) / "public snapshot"
        self.run_ok(str(ROOT / "scripts/init_project.sh"), str(self.project), "--name", "Release Demo", cwd=ROOT)

    def run_ok(self, *args, cwd=None):
        result = subprocess.run(args, cwd=cwd or self.project, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)

    def test_default_snapshot_is_standalone_and_never_overwritten(self):
        (self.project / "CLAUDE.md").write_text("Internal instructions\n", encoding="utf-8")
        (self.project / ".env").write_text("LOCAL_ONLY=1\n", encoding="utf-8")
        self.run_ok("make", "release-check")
        self.run_ok("make", "release-test")
        inside = self.project / "public"
        rejected = subprocess.run(
            ["make", "release-export", f"RELEASE_DIR={inside}"], cwd=self.project, capture_output=True, text=True,
        )
        self.assertNotEqual(rejected.returncode, 0)
        self.assertFalse(inside.exists())
        export = ("make", "release-export", f"RELEASE_DIR={self.output}")
        self.run_ok(*export)
        files = {p.relative_to(self.output).as_posix() for p in self.output.rglob("*") if p.is_file()}
        self.assertEqual(files, {
            "README.md", "README.en.md", "pyproject.toml", "tests/test_public.py",
            "src/release_demo/__init__.py", "src/release_demo/config.py", "utils/__init__.py",
        })
        self.assertFalse((self.output / ".git").exists())
        self.assertTrue((self.project / "AGENTS.md").is_file())
        readme = self.output / "README.md"
        readme.write_text("Keep this edit\n", encoding="utf-8")
        retry = subprocess.run(export, cwd=self.project, capture_output=True, text=True)
        self.assertNotEqual(retry.returncode, 0)
        self.assertEqual(readme.read_text(encoding="utf-8"), "Keep this edit\n")

    def test_explicit_mapping_leaves_tracked_sibling_private(self):
        configs = self.project / "configs"
        (configs / "public.yaml").write_bytes(b"seed: 42\n")
        (configs / "private.yaml").write_bytes(b"internal: true\n")
        with (self.project / "tools/release-files.txt").open("a", encoding="utf-8") as manifest:
            manifest.write("\nconfigs/public.yaml -> configs/example.yaml\n")
        self.run_ok("git", "add", "configs", "tools/release-files.txt")
        self.run_ok(
            "git", "-c", "user.name=Tests", "-c", "user.email=tests@example.invalid",
            "commit", "-qm", "Approve one public example",
        )
        self.run_ok("make", "release-export", f"RELEASE_DIR={self.output}")
        exported = self.output / "configs"
        self.assertEqual(list(exported.iterdir()), [exported / "example.yaml"])
        self.assertEqual((exported / "example.yaml").read_bytes(), b"seed: 42\n")
        self.run_ok(
            "uv", "run", "--isolated", "--no-project", "--python", "3.12", "--with", ".",
            "python", "-I", "-c",
            "from release_demo.config import load_config\n"
            "assert load_config('example') == {'seed': 42}\n",
            cwd=self.output,
        )

    def test_bilingual_readmes_use_one_reviewed_figure_from_commit_to_export(self):
        figures = self.project / "publications/figures"
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"><circle cx="5" cy="5" r="4"/></svg>'
        tex = r"\begin{figure}\begin{tikzpicture}\draw (0,0) circle (4pt);\end{tikzpicture}\caption{Overview}\end{figure}"
        for name in ("diagram", "draft"):
            (figures / f"{name}.svg").write_bytes(svg)
            (figures / f"{name}.tex").write_text(tex, encoding="utf-8")
        pages = {
            "README.md": "![架构](figures/overview.svg)\n[English](README.en.md)\n",
            "README.en.md": '<img width="80%"\n    src="figures/overview.svg?raw=true" alt="Overview">\n[中文](README.md)\n',
        }
        for name, content in pages.items():
            (self.project / "docs/public" / name).write_text(content, encoding="utf-8")
        with (self.project / "README.md").open("a", encoding="utf-8") as internal:
            internal.write("\n![内部](publications/figures/diagram.svg)\n")
        with (self.project / "tools/release-files.txt").open("a", encoding="utf-8") as manifest:
            manifest.write("\npublications/figures/diagram.svg -> figures/overview.svg\n")
        self.run_ok("git", "add", "README.md", "docs/public", "publications/figures", "tools/release-files.txt")
        self.run_ok(
            "git", "-c", "user.name=Tests", "-c", "user.email=tests@example.invalid",
            "commit", "-qm", "Publish the overview in both languages",
        )
        self.run_ok("make", "check")
        self.run_ok("make", "release-check")
        self.run_ok("make", "release-test")
        self.run_ok("make", "release-export", f"RELEASE_DIR={self.output}")
        for name, content in pages.items():
            self.assertEqual((self.output / name).read_text(encoding="utf-8"), content)
        self.assertEqual((self.output / "figures/overview.svg").read_bytes(), svg)
        self.assertEqual([p.name for p in (self.output / "figures").iterdir()], ["overview.svg"])
        for private in ("publications", "docs", "tools", ".git", "AGENTS.md", "CLAUDE.md"):
            self.assertFalse((self.output / private).exists(), private)
        self.assertFalse((self.project / "figures").exists())
        self.run_ok("git", "diff", "--exit-code", "HEAD")
