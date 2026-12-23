from contextlib import redirect_stdout
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import yaml

from tools.lint import check_graph


VALID_CONFIG = {
    "version": "v1.0.0",
    "revision": "a0eb53a0573e2914627452510a776eb6f2b65d49",
    "plugins": ["yaml-editor", "json-viewer", "git-graph"],
    "graph": {
        "nodes_from": "tools/lint/graph-nodes.txt",
        "showAttachments": True,
        "hideUnresolved": True,
        "showTags": False,
        "showOrphans": True,
    },
}


class GraphLintTests(unittest.TestCase):
    def init_repo_without_obsidian(self, root, write_config=True):
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        (root / ".gitignore").write_text("/.obsidian/\n", encoding="utf-8")
        (root / "tools/lint").mkdir(parents=True)
        allowlist = root / "tools/lint/graph-nodes.txt"
        graph = root / ".obsidian/graph.json"
        config = root / "obsidian.yaml"
        if write_config:
            config.write_text(yaml.safe_dump(VALID_CONFIG, sort_keys=False), encoding="utf-8")
        return allowlist, graph, config

    def test_repository_graph_passes(self):
        out = io.StringIO()
        with redirect_stdout(out):
            check_graph.main(["--repository"])
        self.assertIn("OK: graph checks passed", out.getvalue())

    def test_repository_mode_passes_without_obsidian_on_valid_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            allowlist, graph, config = self.init_repo_without_obsidian(root)
            (root / "1 Root.md").write_text("# Root\n", encoding="utf-8")
            (root / "research/notes").mkdir(parents=True)
            (root / "research/notes/1.1 Child.md").write_text("# Child\n", encoding="utf-8")
            allowlist.write_text("1 Root.md\nresearch/notes/1.1 Child.md\n", encoding="utf-8")

            out = io.StringIO()
            with patch.object(check_graph, "ROOT", root), \
                 patch.object(check_graph, "ALLOWLIST", allowlist), \
                 patch.object(check_graph, "GRAPH", graph), \
                 patch.object(check_graph, "CONFIG", config), \
                 redirect_stdout(out):
                check_graph.main(["--repository"])
            self.assertIn("OK: graph checks passed", out.getvalue())

    def test_catches_missing_and_renamed_leftovers_with_line_and_fix(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            allowlist, graph, config = self.init_repo_without_obsidian(root)
            (root / "1 Root.md").write_text("# Root\n", encoding="utf-8")
            old_note = root / "1.1 Old Name.md"
            old_note.write_text("# Old\n", encoding="utf-8")
            allowlist.write_text("1 Root.md\n1.1 Old Name.md\n", encoding="utf-8")
            old_note.rename(root / "1.1 New Name.md")

            with patch.object(check_graph, "ROOT", root), \
                 patch.object(check_graph, "ALLOWLIST", allowlist), \
                 patch.object(check_graph, "GRAPH", graph), \
                 patch.object(check_graph, "CONFIG", config):
                with self.assertRaises(SystemExit) as ctx:
                    check_graph.main(["--repository"])
            message = str(ctx.exception)
            self.assertIn(f"{allowlist}:2:", message)
            self.assertIn("1.1 Old Name.md", message)
            self.assertIn("graph-nodes.txt", message)

    def test_catches_case_mismatch_duplicates_and_invalid_entries_with_lines(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            allowlist, graph, _ = self.init_repo_without_obsidian(root)
            (root / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
            (root / "subdir").mkdir()

            allowlist.write_text(
                "AGENTS.md\n"
                "agents.md\n"
                "AGENTS.md\n"
                "subdir\n"
                "../escape.md\n"
                "\n",
                encoding="utf-8",
            )
            with patch.object(check_graph, "ROOT", root), \
                 patch.object(check_graph, "ALLOWLIST", allowlist), \
                 patch.object(check_graph, "GRAPH", graph):
                with self.assertRaises(ValueError) as ctx:
                    check_graph.graph_paths()
            message = str(ctx.exception)
            for line_no in (2, 3, 4, 5, 6):
                self.assertIn(f"{allowlist}:{line_no}:", message)

    def test_repository_mode_validates_obsidian_yaml_with_line_numbers(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            allowlist, graph, config = self.init_repo_without_obsidian(root, write_config=False)
            (root / "1 Root.md").write_text("# Root\n", encoding="utf-8")
            allowlist.write_text("1 Root.md\n", encoding="utf-8")

            with patch.object(check_graph, "ROOT", root), \
                 patch.object(check_graph, "ALLOWLIST", allowlist), \
                 patch.object(check_graph, "GRAPH", graph), \
                 patch.object(check_graph, "CONFIG", config):
                with self.assertRaises(SystemExit) as missing_ctx:
                    check_graph.main(["--repository"])
                self.assertIn("obsidian.yaml:1:", str(missing_ctx.exception))

                config.write_text("- not-a-mapping\n", encoding="utf-8")
                with self.assertRaises(SystemExit) as scalar_ctx:
                    check_graph.main(["--repository"])
                self.assertIn("YAML mapping", str(scalar_ctx.exception))

                config.write_text("plugins: [\n", encoding="utf-8")
                with self.assertRaises(SystemExit) as syntax_ctx:
                    check_graph.main(["--repository"])
                self.assertIn("invalid YAML", str(syntax_ctx.exception))

                bad_config = {
                    "revision": "main",
                    "plugins": ["yaml-editor", "yaml-editor"],
                    "extra_local_state": True,
                    "graph": {
                        "nodes_from": "wrong/path.txt",
                        "showAttachments": False,
                        "hideUnresolved": "true",
                        "showTags": True,
                    },
                }
                config.write_text(yaml.safe_dump(bad_config, sort_keys=False), encoding="utf-8")
                with self.assertRaises(SystemExit) as fields_ctx:
                    check_graph.main(["--repository"])
                message = str(fields_ctx.exception)
                self.assertRegex(message, r"obsidian\.yaml:\d+: revision must be a pinned")
                self.assertRegex(message, r"obsidian\.yaml:\d+: duplicate plugin")
                self.assertRegex(message, r"obsidian\.yaml:\d+: unexpected top-level key")
                self.assertIn("graph.nodes_from", message)
                self.assertIn("graph.showAttachments", message)
                self.assertIn("graph.hideUnresolved", message)
                self.assertIn("graph.showTags", message)
                self.assertIn("graph.showOrphans", message)

    def test_catches_tracked_obsidian_and_missing_gitignore(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            allowlist, graph, config = self.init_repo_without_obsidian(root)
            (root / "1 Root.md").write_text("# Root\n", encoding="utf-8")
            allowlist.write_text("1 Root.md\n", encoding="utf-8")
            (root / ".gitignore").write_text("", encoding="utf-8")

            with patch.object(check_graph, "ROOT", root), \
                 patch.object(check_graph, "ALLOWLIST", allowlist), \
                 patch.object(check_graph, "GRAPH", graph), \
                 patch.object(check_graph, "CONFIG", config):
                with self.assertRaises(SystemExit) as ctx:
                    check_graph.main(["--repository"])
            self.assertIn(".gitignore:1:", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
