from pathlib import Path
import subprocess
import tempfile
import unittest

from tools.lint.release import MANIFEST, build_snapshot, parse_manifest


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
