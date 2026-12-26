from pathlib import Path
import subprocess
import tempfile
import unittest

from tools.lint import check_links, check_visual_sources
from tools.lint.release import build_snapshot
from tools.lint.release_manifest import MANIFEST, parse_manifest


class ReleasePolicyTests(unittest.TestCase):
    def test_private_and_ambiguous_paths_are_rejected_on_both_sides(self):
        for name in (
            ".agents/environment.json", ".cursor/environment.json", "docs/handoff.json",
            "experiments/manifests/trial.json", "AGENTS.md", "src/nested/agents.MD", "CLAUDE.md", "docs/CLAUDE.local.md",
            ".git/config", ".claude/settings.json", ".codex/config.toml", ".cursor/rules/a",
            ".copier-answers.yml", ".obsidian/app.json", "obsidian.yaml", "configs/.env.dev",
            "../outside", "/absolute", "docs/../../outside", "dir//name", "./name", "src/",
            "C:/private", "src\\file", "*.py", "src/**", ".git /config", "CLAUDE.md.",
        ):
            for rule in (f"{name} -> public", f"public -> {name}"):
                with self.subTest(rule=rule), self.assertRaisesRegex(ValueError, "release-files.txt:1:"):
                    parse_manifest(rule)

    def test_manifest_must_have_unique_public_paths(self):
        for text in ("", " \n", "A.md\nB.md -> a.md", "x -> café\ny -> cafe\u0301"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_manifest(text)


class ReleaseSnapshotTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "private"
        self.root.mkdir()
        self.snapshot = Path(temp.name) / "public"
        self.snapshot.mkdir()
        self.git("init", "-q")
        self.manifest = self.root / MANIFEST
        self.manifest.parent.mkdir()

    def git(self, *args):
        subprocess.run(
            ["git", "-c", "user.name=Tests", "-c", "user.email=tests@example.invalid", *args],
            cwd=self.root, check=True,
        )

    def commit(self, rules):
        self.manifest.write_text(rules, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", "Record release rules")

    def test_symlink_cannot_publish_private_content(self):
        (self.root / "AGENTS.md").write_text("internal", encoding="utf-8")
        (self.root / "alias").symlink_to("AGENTS.md")
        self.commit("alias -> README.md")
        with self.assertRaisesRegex(ValueError, "committed regular file"):
            build_snapshot(self.root, self.snapshot)
        self.assertFalse((self.snapshot / "README.md").exists())

    def test_force_added_ignored_files_are_not_publishable(self):
        (self.root / ".gitignore").write_text("private.key\n", encoding="utf-8")
        (self.root / "private.key").touch()
        self.git("add", "-f", "private.key")
        self.commit("private.key -> public.txt")
        with self.assertRaisesRegex(ValueError, "private.key"):
            build_snapshot(self.root, self.snapshot)

    def test_only_committed_files_can_be_exported(self):
        self.commit("draft.txt")
        (self.root / "draft.txt").touch()
        with self.assertRaisesRegex(ValueError, "committed regular file"):
            build_snapshot(self.root, self.snapshot)
        self.manifest.write_text("other.txt", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "tracked changes"):
            build_snapshot(self.root, self.snapshot)

    def test_links_are_checked_after_mapping_in_the_public_tree(self):
        (self.root / "private.md").touch()
        (self.root / "guide.md").write_text("[internal](private.md)\n", encoding="utf-8")
        self.commit("guide.md -> README.md")
        with self.assertRaisesRegex(ValueError, "README.md:1: broken Markdown link"):
            build_snapshot(self.root, self.snapshot)

    def test_public_links_follow_the_manifest_in_the_same_git_view(self):
        page = self.root / "docs/public/README.md"
        page.parent.mkdir(parents=True)
        page.write_text("![Plot](../figures/plot%201.svg?raw=1#plot)\n", encoding="utf-8")
        asset = self.root / "publications/figures/result.svg"
        asset.parent.mkdir(parents=True)
        asset.touch()
        rule = "docs/public/README.md -> guide/start.md\n"
        self.commit(rule + "publications/figures/result.svg -> figures/plot 1.svg\n")
        self.manifest.write_text(rule, encoding="utf-8")
        self.assertEqual(check_links.check(root=self.root, staged=True), ([], 1))
        errors, _ = check_links.check(root=self.root)
        self.assertIn("unpublished 'figures/plot 1.svg'", errors[0])
        self.git("add", MANIFEST)
        self.git("restore", "--source=HEAD", "--worktree", MANIFEST)
        self.assertEqual(check_links.check(root=self.root, staged=True)[0], errors)
        self.assertEqual(check_links.check(root=self.root), ([], 1))
        asset.unlink()
        self.assertIn("missing source", check_links.check(root=self.root)[0][0])

    def test_public_page_cannot_use_private_fallbacks_or_escape_the_snapshot(self):
        page = self.root / "docs/public/README.md"
        page.parent.mkdir(parents=True)
        (page.parent / "draft.svg").touch()
        self.manifest.write_text("docs/public/README.md -> README.md\n", encoding="utf-8")
        for dest in ("draft.svg", "../../publications/figures/private.svg", "%2e%2e/outside.svg", "/logo.svg"):
            with self.subTest(dest=dest):
                page.write_text(f'<img src="{dest}">', encoding="utf-8")
                errors, _ = check_links.check(root=self.root)
                self.assertEqual(len(errors), 1)
                self.assertIn("docs/public/README.md:1:", errors[0])

    def test_remapping_an_existing_image_requires_its_internal_tex_source(self):
        page = self.root / "docs/public/README.md"
        page.parent.mkdir(parents=True)
        page.write_text("![Overview](figures/overview.svg)", encoding="utf-8")
        figures = self.root / "publications/figures"
        figures.mkdir(parents=True)
        for name in ("old.svg", "new.svg"):
            (figures / name).touch()
        rules = "docs/public/README.md -> README.md\npublications/figures/old.svg -> figures/overview.svg"
        self.commit(rules)
        self.manifest.write_text(rules.replace("old.svg", "new.svg"), encoding="utf-8")
        self.git("add", MANIFEST)
        errors = check_visual_sources.check("HEAD", ":", root=self.root)
        self.assertEqual(len(errors), 1)
        self.assertIn("missing editable LaTeX source publications/figures/new.tex", errors[0])

    def test_export_rechecks_multiline_html_without_releasing_private_files(self):
        (self.root / "guide.md").write_text(
            '<img alt="Overview"\n    src="figures/private.svg?raw=true" />\n',
            encoding="utf-8",
        )
        (self.root / "figures").mkdir()
        (self.root / "figures/private.svg").touch()
        self.commit("guide.md -> README.md")
        with self.assertRaisesRegex(ValueError, "README.md:1: broken image link"):
            build_snapshot(self.root, self.snapshot)
        self.assertFalse((self.snapshot / "figures").exists())

    def test_export_requires_exact_case_even_on_case_insensitive_filesystems(self):
        (self.root / "guide.md").write_text("![Overview](figures/Overview.svg)", encoding="utf-8")
        (self.root / "diagram.svg").touch()
        self.commit("guide.md -> README.md\ndiagram.svg -> figures/overview.svg")
        with self.assertRaisesRegex(ValueError, "broken image link 'figures/Overview.svg'"):
            build_snapshot(self.root, self.snapshot)
