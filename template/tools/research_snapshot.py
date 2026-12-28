"""Record and verify selected, committed research files without running the experiment."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCOPE = {
    "config": ("configs/", "experiments/study/"),
    "input": ("datasets/manifests/", "benchmarks/", "models/", "experiments/"),
    "output": (
        "experiments/",
        "publications/figures/",
        "research/explorations/",
        "research/reproductions/",
    ),
}
OID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def git(*args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", "--literal-pathspecs", *args],
        cwd=ROOT,
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1"},
    )


def blob(commit, name):
    entry = git("ls-tree", "-z", commit, "--", name)
    if not entry:
        return None
    metadata, path = entry.rstrip(b"\0").split(b"\t", 1)
    mode, kind, oid = metadata.split()
    require(
        path == name.encode() and kind == b"blob" and mode in (b"100644", b"100755"),
        f"expected a regular Git file: {name}",
    )
    return oid.decode()


def template_version(commit):
    oid = blob(commit, ".copier-answers.yml")
    require(oid is not None, "commit the Copier answers before recording snapshots")
    answers = yaml.safe_load(git("cat-file", "blob", oid))
    revision = answers["_commit"]
    require(
        isinstance(revision, str) and re.fullmatch(r"[a-zA-Z0-9_.+-]+", revision),
        "invalid Copier version",
    )
    return revision


def validate_name(role, name):
    require(
        isinstance(name, str) and name.startswith(SCOPE[role]),
        f"unexpected {role} path",
    )
    parts = name.split("/")
    require(
        all(part and not part.startswith(".") and part.isprintable() for part in parts)
        and not set(name).intersection("\\:"),
        "use a regular repository-relative path",
    )


def measure(stream, destination=None):
    digest = hashlib.sha256()
    size = 0
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        if not size:
            require(
                not block.startswith(b"version https://git-lfs.github.com/spec/"),
                "Git LFS pointer only. Verify the original with its delivery manifest.",
            )
        size += len(block)
        digest.update(block)
        if destination is not None:
            destination.write(block)
    return {"bytes": size, "sha256": digest.hexdigest()}


def read_artifact(commit, name, checkout, dest):
    oid = blob(commit, name)
    require(oid is not None, f"missing committed file: {name}")
    with subprocess.Popen(
        ["git", "--no-replace-objects", "cat-file", "blob", oid],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1"},
    ) as child:
        if dest is None:
            info = measure(child.stdout)
        else:
            output = dest / name
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("xb") as target:
                info = measure(child.stdout, target)
        require(child.wait() == 0, f"cannot read Git object for {name}")
    if checkout:
        path = ROOT / name
        require(
            path.resolve() == path and path.is_file(), f"missing or linked file: {name}"
        )
        with path.open("rb") as stream:
            require(measure(stream) == info, f"checkout differs from snapshot: {name}")
    return info


def snapshot(commit, files, *, checkout=False, dest=None):
    require(
        isinstance(commit, str) and OID.fullmatch(commit), "expected a full commit ID"
    )
    try:
        kind = git("cat-file", "-t", commit)
    except subprocess.CalledProcessError:
        raise ValueError(
            "snapshot commit unavailable. Fetch the recorded history and retry."
        ) from None
    require(kind == b"commit\n", "expected a Git commit")
    version = template_version(commit)
    require(isinstance(files, list) and files, "no snapshot files")
    roles = {role: [] for role in SCOPE}
    seen = set()
    for item in files:
        role, name = item["role"], item["path"]
        if role == "lock":
            require(name == "uv.lock", "unexpected lock file")
            continue
        validate_name(role, name)
        require(name not in seen, f"duplicate artifact: {name}")
        seen.add(name)
        roles[role].append(name)
    require(
        len(roles["config"]) == 1 and roles["output"],
        "need one config and at least one output",
    )
    if blob(commit, "uv.lock"):
        roles["lock"] = ["uv.lock"]
    rows = [
        {"role": role, "path": name, **read_artifact(commit, name, checkout, dest)}
        for role, names in roles.items()
        for name in sorted(names)
    ]
    return {
        "version": 1,
        "commit": commit,
        "template": version,
        "files": rows,
    }


def encode(record):
    return json.dumps(record, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    create = commands.add_parser(
        "record", help="record selected files from HEAD and their local copies"
    )
    create.add_argument("manifest", type=Path)
    create.add_argument("--config", required=True)
    create.add_argument("--input", action="append", default=[])
    create.add_argument("--output", action="append", required=True)
    verify = commands.add_parser(
        "verify", help="verify the stored Git revision without changing HEAD"
    )
    verify.add_argument("manifest", type=Path)
    verify.add_argument(
        "--checkout", action="store_true", help="also compare the current working files"
    )
    restore = commands.add_parser(
        "restore", help="recover only the verified files into a NEW directory"
    )
    restore.add_argument("manifest", type=Path)
    restore.add_argument("directory", type=Path)
    args = parser.parse_args()
    if args.operation == "record":
        files = [{"role": "config", "path": args.config}]
        for role in ("input", "output"):
            files.extend({"role": role, "path": name} for name in getattr(args, role))
        record = snapshot(
            git("rev-parse", "HEAD").decode().strip(), files, checkout=True
        )
        with args.manifest.open("x", encoding="utf-8") as stream:
            stream.write(encode(record))
    else:
        record = json.loads(args.manifest.read_bytes())
        restore_to = args.directory.resolve() if args.operation == "restore" else None
        if restore_to is not None:
            require(
                not restore_to.exists() and not args.directory.is_symlink(),
                "choose a new directory",
            )
        with tempfile.TemporaryDirectory(
            dir=restore_to.parent if restore_to else None
        ) as temp:
            staged = Path(temp) / "files" if restore_to else None
            verified = snapshot(
                record["commit"],
                record["files"],
                checkout=getattr(args, "checkout", False),
                dest=staged,
            )
            require(
                encode(verified) == encode(record),
                "snapshot does not match the recorded Git revision",
            )
            if staged is not None and restore_to is not None:
                require(not restore_to.exists(), "choose a new directory")
                staged.rename(restore_to)
    print(
        f"{args.operation}: {len(record['files'])} files at {record['commit']} (template {record['template']})"
    )


if __name__ == "__main__":
    try:
        main()
    except (
        KeyError,
        TypeError,
        OSError,
        ValueError,
        subprocess.CalledProcessError,
        yaml.YAMLError,
    ) as exc:
        sys.exit(f"Snapshot failed: {exc}")
