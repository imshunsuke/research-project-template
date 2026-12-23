"""Reject code comments outside permitted shebangs and PEP 723 script headers."""
import argparse
from functools import lru_cache
import io
import os
import shlex
import subprocess
import sys
import tokenize
import tomllib
from pathlib import Path

if __package__:
    from .git_paths import ensure_git_repo
else:
    from git_paths import ensure_git_repo


ROOT = Path(__file__).resolve().parents[2]
LANGUAGES = {
    ".sh": "bash",
    ".bash": "bash",
    ".css": "css",
    ".html": "html",
    ".htm": "html",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "javascript",
    ".py": "python",
}


@lru_cache(maxsize=1)
def load_parsers():
    """Import tree-sitter language parsers on demand for non-Python sources."""
    try:
        import tree_sitter_bash
        import tree_sitter_css
        import tree_sitter_html
        import tree_sitter_javascript
        from tree_sitter import Language, Parser
    except ImportError as error:
        raise RuntimeError(
            "tools/lint/comment-requirements.txt:1: missing tree-sitter dependencies "
            f"({error}); run with 'uv run --no-project --with-requirements tools/lint/comment-requirements.txt "
            "python tools/lint/check_comments.py' or 'pip install -r tools/lint/ci-requirements.txt'"
        ) from error
    return {
        name: Parser(Language(module.language()))
        for name, module in {
            "bash": tree_sitter_bash,
            "css": tree_sitter_css,
            "html": tree_sitter_html,
            "javascript": tree_sitter_javascript,
        }.items()
    }


def project_package_name(root=None):
    """Read the distribution name from pyproject.toml if present."""
    repo_root = ROOT if root is None else root
    pyproject = repo_root / "pyproject.toml"
    if not pyproject.is_file():
        return None
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    name = data.get("project", {}).get("name")
    return name if isinstance(name, str) and name else None


def script_metadata(lines, path, root=None):
    """Return 1-based line numbers belonging to a valid PEP 723 metadata block."""
    repo_root = ROOT if root is None else root
    try:
        start = lines.index("# /// script")
        end = lines.index("# ///", start + 1)
    except ValueError:
        return set()
    body = lines[start + 1:end]
    if not body or any(not line.startswith("# ") or "#" in line[2:] for line in body):
        return set()
    try:
        fields = tomllib.loads("\n".join(line[2:] for line in body))
    except tomllib.TOMLDecodeError:
        return set()
    if "tool" in fields:
        pkg_name = project_package_name(repo_root)
        if not pkg_name:
            return set()
        source = fields.pop("tool")
        rel_root = os.path.relpath(repo_root, (repo_root / path).parent)
        expected = {"uv": {"sources": {pkg_name: {"path": rel_root, "editable": True}}}}
        if source != expected or not isinstance(fields.get("dependencies"), list) or pkg_name not in fields["dependencies"]:
            return set()
    if not fields or fields.keys() - {"requires-python", "dependencies"}:
        return set()
    return set(range(start + 1, end + 2))


def syntax_comments(language, source, offset=0):
    """Yield 1-based comment line numbers in a tree-sitter parsed source buffer."""
    parsers = load_parsers()
    nodes = [parsers[language].parse(source).root_node]
    while nodes:
        node = nodes.pop()
        line = offset + node.start_point.row + 1
        if node.type in {"comment", "html_comment", "hash_bang_line"}:
            if node.start_byte == 0 and language in {"bash", "javascript"} and node.text.startswith(b"#!"):
                continue
            yield line
        elif language == "html" and node.type == "raw_text":
            embedded = {"style_element": "css", "script_element": "javascript"}.get(node.parent.type)
            if embedded:
                yield from syntax_comments(embedded, node.text, line - 1)
        else:
            nodes.extend(reversed(node.children))


def comment_lines(path, data, root=None):
    """Yield 1-based disallowed comment line numbers for a source file."""
    language = LANGUAGES.get(path.suffix)
    if language is None and data.startswith(b"#!"):
        words = shlex.split(os.fsdecode(data.splitlines()[0][2:]))
        names = {Path(word).name for word in words}
        if names & {"sh", "bash"}:
            language = "bash"
        elif names & {"python", "python3"}:
            language = "python"
    if language == "python":
        encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
        allowed = script_metadata(data.decode(encoding).splitlines(), path, root=root)
        for token in tokenize.tokenize(io.BytesIO(data).readline):
            if token.type != tokenize.COMMENT or token.start[0] in allowed:
                continue
            if token.start == (1, 0) and token.string.startswith("#!"):
                continue
            yield token.start[0]
    elif language:
        yield from syntax_comments(language, data)


def checked_path(path):
    """Return True if the path should be scanned for prohibited comments."""
    if path.parts[:1] == (".obsidian",):
        return False
    return path.suffix in LANGUAGES or path.parent == Path(".githooks")


def staged_sources(root=None):
    repo_root = ROOT if root is None else root
    diff = subprocess.check_output(
        ["git", "diff", "--cached", "--raw", "--no-abbrev", "--no-renames", "-z", "--"],
        cwd=repo_root,
    ).split(b"\0")
    for header, name in zip(diff[0:-1:2], diff[1::2]):
        _, mode, _, oid, _ = header.split()
        path = Path(os.fsdecode(name))
        if mode in {b"100644", b"100755"} and checked_path(path):
            yield path, subprocess.check_output(["git", "cat-file", "blob", oid], cwd=repo_root)


def worktree_sources(root=None):
    repo_root = ROOT if root is None else root
    files = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=repo_root,
    )
    for raw in filter(None, files.split(b"\0")):
        path = Path(os.fsdecode(raw))
        file = repo_root / path
        if checked_path(path) and file.is_file() and not file.is_symlink():
            yield path, file.read_bytes()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staged", action="store_true", help="check files in the pending commit")
    args = parser.parse_args(argv)
    failed = False
    try:
        ensure_git_repo(ROOT)
        sources = list(staged_sources() if args.staged else worktree_sources())
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1
    try:
        for path, data in sources:
            for line in comment_lines(path, data):
                print(
                    f"{path}:{line}: code comments are prohibited; "
                    "remove the comment and express intent through naming or docstrings",
                    file=sys.stderr,
                )
                failed = True
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        return 1
    if not failed:
        print("OK: no code comments")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
