"""Build a standalone public snapshot from individually reviewed Git files."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from .check_links import check_files
from .git_paths import ROOT
from .release_manifest import MANIFEST, parse_manifest


def check_ignored(root, names):
    """Apply Git ignore rules even when a file has been force-added."""
    ignored = subprocess.run(
        ["git", "check-ignore", "--no-index", "--stdin", "-z"], cwd=root,
        input=b"".join(os.fsencode(name) + b"\0" for name in sorted(names)),
        stdout=subprocess.PIPE,
    )
    if ignored.returncode == 0:
        path = os.fsdecode(ignored.stdout.split(b"\0")[0])
        raise ValueError(f"{MANIFEST}: Git ignores {path!r}. Remove the mapping or review ignore rules")
    if ignored.returncode != 1:
        ignored.check_returncode()


def build_snapshot(root, snapshot):
    """Read only regular blobs from one commit, never files from the working tree."""
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root)

    if git("rev-parse", "--show-prefix").strip():
        raise ValueError("initialize this project as its own Git repository before exporting")
    commit = git("rev-parse", "--verify", "HEAD").decode().strip()
    if git("diff", "--name-only", "-z", commit, "--"):
        raise ValueError("tracked changes found. Review and commit them before exporting HEAD")
    entries = {}
    for record in git("ls-tree", "-rz", commit).split(b"\0"):
        if record:
            meta, name = record.split(b"\t", 1)
            mode, _, oid = meta.decode().split()
            if mode in {"100644", "100755"}:
                entries[os.fsdecode(name)] = (mode, oid)

    def regular_file(name):
        if name not in entries:
            raise ValueError(f"{MANIFEST}: {name!r} must be a committed regular file in HEAD")
        return entries[name]

    _, manifest_oid = regular_file(MANIFEST)
    files = parse_manifest(git("cat-file", "blob", manifest_oid).decode())
    check_ignored(root, set(files) | set(files.values()))
    for target, source in files.items():
        mode, oid = regular_file(source)
        output = snapshot / target
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("xb") as stream:
            subprocess.run(["git", "cat-file", "blob", oid], cwd=root, stdout=stream, check=True)
        if mode == "100755":
            output.chmod(0o755)
    errors, _ = check_files(snapshot, set(files), snapshot=True)
    if errors:
        raise ValueError("\n".join(errors))
    return commit, files


def export_path(name):
    """Reserve only a new name outside the private checkout."""
    path = Path(name)
    dest = path.parent.resolve(strict=True) / path.name
    if dest.is_relative_to(ROOT) or dest.exists() or dest.is_symlink():
        raise ValueError(f"choose a new RELEASE_DIR outside the project, got {dest}")
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "export", "test"))
    args = parser.parse_args()
    dest = export_path(os.environ.get("RELEASE_DIR", "")) if args.action == "export" else None
    with tempfile.TemporaryDirectory(dir=dest.parent if dest else None) as temp:
        snapshot = Path(temp) / "public"
        snapshot.mkdir()
        commit, files = build_snapshot(ROOT, snapshot)
        print(f"Release candidate from {commit}")
        for target, source in files.items():
            print(f"  {source} -> {target}")
        print(f"OK: {len(files)} public files", flush=True)
        if dest:
            snapshot.rename(dest)
            print(f"Exported {dest}")
        elif args.action == "test":
            subprocess.run(
                ["uv", "run", "--isolated", "--no-project", "--with", ".",
                 "python", "-I", "-m", "unittest", "discover", "-s", "tests"],
                cwd=snapshot, check=True,
            )


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"Release failed: {error}")
