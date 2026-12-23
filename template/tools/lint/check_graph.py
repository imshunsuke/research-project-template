"""Check the shared Obsidian configuration, graph-nodes allowlist, and .obsidian isolation."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

if __package__:
    from .git_paths import ensure_git_repo
else:
    from git_paths import ensure_git_repo


ROOT = Path(__file__).resolve().parents[2]
GRAPH = ROOT / ".obsidian/graph.json"
ALLOWLIST = Path(__file__).with_name("graph-nodes.txt")
CONFIG = ROOT / "obsidian.yaml"

ALLOWED_TOP_KEYS = {"version", "revision", "plugins", "graph"}
REVISION_RE = re.compile(r"^[0-9a-f]{40}$")
REQUIRED = {
    "showAttachments": True,
    "hideUnresolved": True,
    "showTags": False,
    "showOrphans": True,
}


def exact_file_exists(root, path):
    """Return True if path exists under root with exact case-sensitive components."""
    current = root
    for part in path.parts:
        try:
            names = os.listdir(current)
        except OSError:
            return False
        if part not in names:
            return False
        current = current / part
    return current.is_file()


def graph_paths(allowlist=None, root=None):
    """Read and validate repository-relative file paths from graph-nodes.txt."""
    allowlist_path = ALLOWLIST if allowlist is None else allowlist
    repo_root = ROOT if root is None else root
    if not allowlist_path.is_file():
        raise ValueError(
            f"{allowlist_path}:1: missing graph node allowlist; create {allowlist_path.name}"
        )
    paths = allowlist_path.read_text(encoding="utf-8").splitlines()
    if not paths:
        return []
    seen = {}
    errors = []
    for lineno, name in enumerate(paths, 1):
        path = Path(name)
        if not name or path.is_absolute() or ".." in path.parts or path.as_posix() != name:
            errors.append(
                f"{allowlist_path}:{lineno}: expected a vault-relative POSIX file path, got {name!r}; "
                f"replace or remove this line in {allowlist_path.name}"
            )
            continue
        if name in seen:
            errors.append(
                f"{allowlist_path}:{lineno}: duplicate graph path {name!r} (first listed at line {seen[name]}); "
                f"remove the duplicate line in {allowlist_path.name}"
            )
            continue
        seen[name] = lineno
        if not exact_file_exists(repo_root, path):
            errors.append(
                f"{allowlist_path}:{lineno}: graph node does not exist: {name!r}; "
                f"update or remove this stale path in {allowlist_path.name}"
            )
    if errors:
        raise ValueError("\n".join(errors))
    return paths


def graph_search(paths):
    """Build the Obsidian global graph search filter matching paths."""
    if not paths:
        return "path:/^$/"
    escaped = [re.sub(r"([\\.^$|?*+()\[\]{}/])", r"\\\1", path) for path in paths]
    return "path:/^(?:" + "|".join(escaped) + ")$/"


def check(options, paths):
    """Validate local .obsidian/graph.json options against required settings and allowlist."""
    for key, expected in {**REQUIRED, "search": graph_search(paths)}.items():
        actual = options.get(key)
        if type(actual) is not type(expected) or actual != expected:
            raise ValueError(f"{GRAPH}:1: graph option {key!r} expected {expected!r}, got {actual!r}")


def check_repository(root=None):
    """Verify .obsidian/ is ignored by Git and contains zero tracked files."""
    repo_root = ROOT if root is None else root
    ensure_git_repo(repo_root)
    tracked = subprocess.check_output(["git", "ls-files", "--", ".obsidian"], cwd=repo_root)
    if tracked:
        first = os.fsdecode(tracked.splitlines()[0])
        raise ValueError(
            f"{first}:1: local .obsidian/ files must not be committed to Git; "
            "run 'git rm -r --cached .obsidian' and keep '/.obsidian/' in .gitignore"
        )
    for probe in (".obsidian/graph.json", ".obsidian/plugins/sample/main.js"):
        ignored = subprocess.run(
            ["git", "check-ignore", "--quiet", "--no-index", probe],
            cwd=repo_root,
        )
        if ignored.returncode != 0:
            raise ValueError(
                f"{repo_root / '.gitignore'}:1: .obsidian/ is not ignored by Git; "
                "add '/.obsidian/' to .gitignore"
            )


def _mapping_entries(node):
    return {key_node.value: (key_node, val_node) for key_node, val_node in node.value}


def check_config(config_path=None, allowlist_path=None, root=None):
    """Validate obsidian.yaml schema, pinned revision, plugins, and graph settings."""
    repo_root = ROOT if root is None else root
    allow_path = ALLOWLIST if allowlist_path is None else allowlist_path
    cfg_path = CONFIG if config_path is None else config_path
    if not cfg_path.is_file():
        raise ValueError(
            f"{cfg_path}:1: missing Obsidian configuration file; "
            f"restore {cfg_path.name} at the repository root"
        )
    raw = cfg_path.read_text(encoding="utf-8")
    try:
        import yaml
    except ImportError as error:
        raise ValueError(
            "tools/lint/ci-requirements.txt:1: missing PyYAML; "
            "run with 'uv run --no-project --with-requirements tools/lint/ci-requirements.txt "
            "python tools/lint/check_graph.py --repository' or install PyYAML"
        ) from error
    try:
        root_node = yaml.compose(raw)
        config = yaml.safe_load(raw)
    except yaml.YAMLError as error:
        line = getattr(getattr(error, "problem_mark", None), "line", 0) + 1
        raise ValueError(f"{cfg_path}:{line}: invalid YAML ({error}); fix syntax in {cfg_path.name}") from error

    if not isinstance(config, dict) or not isinstance(root_node, yaml.MappingNode):
        raise ValueError(
            f"{cfg_path}:1: expected a YAML mapping; "
            f"define version, revision, plugins, and graph in {cfg_path.name}"
        )

    entries = _mapping_entries(root_node)
    errors = []

    for key in sorted(set(config) - ALLOWED_TOP_KEYS):
        lineno = entries[key][0].start_mark.line + 1
        errors.append(
            f"{cfg_path}:{lineno}: unexpected top-level key {key!r} in {cfg_path.name}; "
            "keep only version, revision, plugins, and graph in Git (local state stays in .obsidian/)"
        )

    revision = config.get("revision")
    if "revision" not in config:
        errors.append(
            f"{cfg_path}:1: missing pinned 'revision'; "
            f"set revision to a 40-character commit SHA in {cfg_path.name}"
        )
    elif not isinstance(revision, str) or not REVISION_RE.fullmatch(revision):
        lineno = entries["revision"][1].start_mark.line + 1
        errors.append(
            f"{cfg_path}:{lineno}: revision must be a pinned 40-hex commit SHA, got {revision!r}; "
            f"pin revision to an immutable commit hash in {cfg_path.name}"
        )

    plugins = config.get("plugins")
    if "plugins" not in config:
        errors.append(
            f"{cfg_path}:1: missing 'plugins' list; "
            f"declare Obsidian plugin IDs under plugins in {cfg_path.name}"
        )
    elif not isinstance(plugins, list) or not plugins:
        lineno = entries["plugins"][0].start_mark.line + 1
        errors.append(
            f"{cfg_path}:{lineno}: 'plugins' must be a non-empty list of plugin IDs; "
            f"list at least one plugin ID under plugins in {cfg_path.name}"
        )
    else:
        seen_plugins = {}
        plugin_nodes = entries["plugins"][1].value
        for idx, plugin_id in enumerate(plugins):
            lineno = plugin_nodes[idx].start_mark.line + 1
            if not isinstance(plugin_id, str) or not plugin_id.strip():
                errors.append(
                    f"{cfg_path}:{lineno}: plugin ID must be a non-empty string; "
                    f"fix entry {idx + 1} under plugins in {cfg_path.name}"
                )
            elif plugin_id in seen_plugins:
                errors.append(
                    f"{cfg_path}:{lineno}: duplicate plugin {plugin_id!r} (first listed at line {seen_plugins[plugin_id]}); "
                    f"remove the duplicate entry in {cfg_path.name}"
                )
            else:
                seen_plugins[plugin_id] = lineno

    graph_cfg = config.get("graph")
    if not isinstance(graph_cfg, dict):
        lineno = entries["graph"][0].start_mark.line + 1 if "graph" in entries else 1
        errors.append(
            f"{cfg_path}:{lineno}: missing or invalid 'graph' mapping; "
            f"configure graph.nodes_from and graph booleans in {cfg_path.name}"
        )
    else:
        graph_entries = _mapping_entries(entries["graph"][1])
        try:
            expected_nodes_from = allow_path.resolve().relative_to(repo_root.resolve()).as_posix()
        except ValueError:
            expected_nodes_from = "tools/lint/graph-nodes.txt"
        nodes_from = graph_cfg.get("nodes_from")
        if not isinstance(nodes_from, str) or nodes_from != expected_nodes_from:
            lineno = (
                graph_entries["nodes_from"][1].start_mark.line + 1
                if "nodes_from" in graph_entries
                else entries["graph"][0].start_mark.line + 1
            )
            errors.append(
                f"{cfg_path}:{lineno}: graph.nodes_from expected {expected_nodes_from!r}, got {nodes_from!r}; "
                f"set graph.nodes_from: {expected_nodes_from} in {cfg_path.name}"
            )
        for key, expected in REQUIRED.items():
            actual = graph_cfg.get(key)
            if type(actual) is not type(expected) or actual != expected:
                lineno = (
                    graph_entries[key][1].start_mark.line + 1
                    if key in graph_entries
                    else entries["graph"][0].start_mark.line + 1
                )
                expected_yaml = "true" if expected else "false"
                errors.append(
                    f"{cfg_path}:{lineno}: graph.{key} expected {expected!r}, got {actual!r}; "
                    f"set graph.{key}: {expected_yaml} in {cfg_path.name}"
                )

    if errors:
        raise ValueError("\n".join(errors))
    return config


def check_view(view, paths):
    """Validate live Obsidian graph renderer state and hierarchy layout."""
    check(view["options"], paths)
    visible = {node[0] for node in view["nodes"]}
    allowed = set(paths)
    if visible != allowed:
        raise ValueError(
            f"{ALLOWLIST}:1: graph nodes differ: extra={sorted(visible - allowed)}, missing={sorted(allowed - visible)}; "
            "run check_graph.py --apply or update tools/lint/graph-nodes.txt"
        )
    points = {}
    for path, x, y, locked in view["nodes"]:
        if x is None or y is None or not locked:
            raise ValueError(f"{GRAPH}:1: layout position missing or unlocked for {path}")
        points[path] = (x, y)
    if not points or len(set(points.values())) != len(points):
        raise ValueError(f"{GRAPH}:1: empty graph or overlapping node positions")
    numbers = {}
    for note in view["notes"]:
        match = re.match(r"^(1(?:\.\d+)*) ", Path(note).name)
        if match:
            numbers[match[1]] = note
    edges = {frozenset(edge) for edge in view["edges"]}
    expected = list(view["attachments"])
    for number, note in numbers.items():
        if note not in points:
            raise ValueError(f"{ALLOWLIST}:1: missing numbered note {note!r} in graph view")
        if "." in number:
            expected.append((numbers[number.rsplit(".", 1)[0]], note))
    for parent, child in expected:
        if frozenset((parent, child)) not in edges:
            raise ValueError(f"{parent}:1: missing graph link to {child}")
        if points[parent][0] >= points[child][0]:
            raise ValueError(f"{parent}:1: expected left-to-right layout to {child}")
    linked = {path for edge in edges for path in edge}
    for path in points.keys() - linked:
        if not path.endswith(".md"):
            raise ValueError(f"{path}:1: unlinked attachment in graph view; link it from a note or remove from graph-nodes.txt")
    print(f"OK: {len(points)} visible nodes, {len(edges)} links, {len(expected)} hierarchy checks")


def check_live(paths):
    """Inspect an open Obsidian desktop vault graph via the Obsidian CLI."""
    query = r"""(() => {
      const leaves = app.workspace.getLeavesOfType("graph").filter(l => l.view.containerEl.getClientRects().length);
      const paths = PATHS;
      const notes = paths.filter(p => p.endsWith(".md"));
      const attachments = notes.filter(p => /^(1(?:\.\d+)*) /.test(p.split("/").pop())).flatMap(note =>
        Object.keys(app.metadataCache.resolvedLinks[note] || {}).filter(p =>
          /\.pdf$|\.png$|\.svg$|\.ya?ml$/i.test(p)
        ).filter(p => paths.includes(p)).map(p => [note, p]));
      return JSON.stringify(leaves.map(l => {
        const r = l.view.renderer;
        return {options:l.view.dataEngine.getOptions(), notes, attachments,
          nodes:r.nodes.map(n=>[n.id,n.x,n.y,n.fx === n.x && n.fy === n.y]),
          edges:r.links.map(e=>[e.source.id,e.target.id])};
      }));
    })()"""
    query = query.replace("PATHS", json.dumps(paths))
    result = subprocess.check_output(
        ["obsidian", f"vault={ROOT.name}", "eval", f"code={query}"],
        cwd=ROOT,
        text=True,
    )
    views = json.loads(result.strip().removeprefix("=> "))
    if not views:
        raise ValueError("Open the global graph in Obsidian first")
    for view in views:
        check_view(view, paths)


def apply_filter(paths):
    """Push the graph-nodes.txt search filter into an open Obsidian graph view."""
    search = json.dumps(graph_search(paths))
    query = f"""(() => {{
      const leaves = app.workspace.getLeavesOfType("graph");
      if (!leaves.length) throw Error("Open the global graph first");
      for (const leaf of leaves) {{
        leaf.view.dataEngine.setOptions({{search: {search}}});
        leaf.view.onOptionsChange();
      }}
      return "applied";
    }})()"""
    result = subprocess.check_output(
        ["obsidian", f"vault={ROOT.name}", "eval", f"code={query}"],
        cwd=ROOT,
        text=True,
    )
    if result.strip() != "=> applied":
        raise ValueError(result.strip())


def main(argv=None):
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--live", action="store_true", help="also inspect the visible Obsidian graph")
    modes.add_argument("--repository", action="store_true", help="check Git isolation and obsidian.yaml without a local vault")
    modes.add_argument("--apply", action="store_true", help="apply the allowlist to the open local graph")
    args = parser.parse_args(argv)
    try:
        ensure_git_repo(ROOT)
        paths = graph_paths()
        check_repository()
        config = check_config()
        if args.apply:
            apply_filter(paths)
        if not args.repository:
            if not GRAPH.is_file():
                raise ValueError(
                    f"{GRAPH}:1: missing local graph.json; "
                    "open Obsidian once or run check_graph.py --repository"
                )
            check(json.loads(GRAPH.read_text(encoding="utf-8")), paths)
            community_plugins = GRAPH.with_name("community-plugins.json")
            if community_plugins.is_file():
                enabled = set(json.loads(community_plugins.read_text(encoding="utf-8")))
                missing_plugins = [p for p in config["plugins"] if p not in enabled]
                if missing_plugins:
                    raise ValueError(
                        f"{community_plugins}:1: missing plugins from obsidian.yaml: {', '.join(missing_plugins)}; "
                        "enable them in Obsidian settings"
                    )
        if args.live:
            check_live(paths)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
    print("OK: graph checks passed")


if __name__ == "__main__":
    main()
