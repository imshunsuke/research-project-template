"""Check the worktree against the reviewed directory list, including empty directories."""
import os
from pathlib import Path
import subprocess
import sys

if __package__:
    from .git_paths import ensure_git_repo, paths as git_paths
else:
    from git_paths import ensure_git_repo, paths as git_paths


ROOT = Path(__file__).resolve().parents[2]
ALLOWLIST = ROOT / "tools/lint/allowed-directories.txt"


def load_allowlist(allowlist_path=None):
    """Validate and return the approved directory set."""
    path = ALLOWLIST if allowlist_path is None else allowlist_path
    if not path.is_file():
        raise ValueError(
            f"{path}:1: missing directory allowlist; restore {path.name} under tools/lint/"
        )
    approved = set()
    seen = {}
    errors = []
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        entry = raw.strip()
        rel = Path(entry)
        if not entry or entry != raw or rel.is_absolute() or ".." in rel.parts or rel.as_posix() != entry:
            errors.append(
                f"{path}:{lineno}: invalid directory entry {raw!r}; "
                f"use a clean repository-relative POSIX path in {path.name}"
            )
            continue
        if entry in seen:
            errors.append(
                f"{path}:{lineno}: duplicate directory {entry!r} (first listed at line {seen[entry]}); "
                f"remove the duplicate line in {path.name}"
            )
            continue
        seen[entry] = lineno
        approved.add(entry)
    if errors:
        raise ValueError("\n".join(errors))
    return approved


def ignored_trees(root):
    """Find directories Git reports as containing only ignored files."""
    entries = git_paths(
        "--no-optional-locks", "status", "--porcelain=v1", "-z", "--no-renames",
        "--ignored=traditional", "--untracked-files=normal", cwd=root,
    )
    return {entry[3:-1] for entry in entries if entry.startswith("!! ") and entry.endswith("/")}


def project_directories(root=None):
    """Collect all non-ignored directories and submodules under the repository root."""
    repo_root = ROOT if root is None else root
    ensure_git_repo(repo_root)
    try:
        index = subprocess.check_output(
            ["git", "ls-files", "--stage", "-z"],
            cwd=repo_root,
            stderr=subprocess.PIPE,
        )
    except subprocess.CalledProcessError as error:
        raise ValueError(
            f"{repo_root}:1: unable to inspect Git index ({error}); run 'git init' at repository root"
        ) from error
    submodules = {
        os.fsdecode(row.split(b"\t", 1)[1])
        for row in index.split(b"\0")
        if row.startswith(b"160000 ")
    }
    local_only = ignored_trees(repo_root)
    directories = set()
    for parent, children, _ in os.walk(repo_root):
        base = Path(parent).relative_to(repo_root)
        paths = [
            (base / name).as_posix()
            for name in children
            if name != ".git" and not (repo_root / base / name).is_symlink()
        ]
        ignored = set()
        if paths:
            check = subprocess.run(
                ["git", "check-ignore", "-z", "--stdin"],
                cwd=repo_root,
                input=b"\0".join(map(os.fsencode, paths)) + b"\0",
                stdout=subprocess.PIPE,
            )
            if check.returncode not in (0, 1):
                check.check_returncode()
            ignored = set(map(os.fsdecode, check.stdout.split(b"\0")))
        visible = set(paths) - ignored - local_only
        directories.update(visible)
        children[:] = [Path(path).name for path in visible - submodules]
    directories.update(submodules)
    return directories


def check(root=None, allowlist_path=None):
    """Return a list of directory layout error messages."""
    repo_root = ROOT if root is None else root
    allow_path = ALLOWLIST if allowlist_path is None else allowlist_path
    approved = load_allowlist(allow_path)
    unexpected = sorted(project_directories(repo_root) - approved)
    rel_allow = allow_path
    try:
        rel_allow = allow_path.relative_to(repo_root)
    except ValueError:
        pass
    return [
        f"{rel_allow}:1: unapproved directory {directory!r}; "
        f"register {directory!r} in {rel_allow} or remove/gitignore it"
        for directory in unexpected
    ]


def main():
    try:
        errors = check()
    except ValueError as error:
        sys.exit(str(error))
    if errors:
        sys.exit("\n".join(errors))
    print("OK: project directory layout")


if __name__ == "__main__":
    main()
