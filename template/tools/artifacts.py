"""Save explicit research files to external storage and recover them by digest."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
MANIFESTS = "experiments/manifests"
ROLES = {"input": "datasets/raw/", "output": "tmp/runs/", "checkpoint": "tmp/runs/"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    hashed = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            hashed.update(block)
    return hashed.hexdigest()


def local(name, prefix):
    require(isinstance(name, str) and name.startswith(prefix), f"expected a path below {prefix}")
    parts = name.split("/")
    require(all(part and not part.startswith(".") and part.isprintable()
                and not set(part).intersection("\\:") for part in parts), "unsafe path")
    path = ROOT / name
    require(path.resolve() == path and not path.is_symlink(), "symbolic links are not allowed")
    return path


def manifest_path(run):
    require(isinstance(run, str) and re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]*", run),
            "use a run name with letters, digits, underscores or hyphens")
    return local(f"{MANIFESTS}/{run}.json", MANIFESTS + "/")


def checked_hash(value):
    require(isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value), "invalid SHA-256")
    return value


def validate(record):
    require(isinstance(record, dict) and type(record.get("version")) is int
            and record["version"] == 1, "unsupported manifest")
    require(record.get("storage", "external") == "external", "unsupported storage")
    require(re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", record["commit"]), "invalid Git commit")
    local(record["config"], "configs/")
    checked_hash(record["config_sha256"])
    checked_hash(record["lock_sha256"])
    rows = record["files"]
    require(isinstance(rows, list) and rows, "no files in manifest")
    seen = set()
    for item in rows:
        role, name = item["role"], item["path"]
        require(role in ROLES, "unknown file role")
        local(name, ROLES[role])
        require(name not in seen, "duplicate file path")
        seen.add(name)
        checked_hash(item["sha256"])


def storage():
    value = os.environ.get("RESEARCH_STORE", "").rstrip("/")
    if value.startswith("s3://"):
        require(re.fullmatch(r"s3://[a-z0-9.-]+/[A-Za-z0-9_./-]+", value)
                and ".." not in value.split("/"), "use s3://bucket/project-prefix")
        return value
    path = Path(value).resolve()
    require(Path(value).is_absolute() and path.is_dir() and not path.is_relative_to(ROOT),
            "set RESEARCH_STORE to an existing absolute directory outside this checkout or s3://bucket/project")
    return path


def copy_object(store, key, file, *, upload=False):
    if isinstance(store, Path):
        target = store / key
        require(target.resolve() == target, "symbolic links in storage are not allowed")
        if upload:
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                publish(file, target, key.split("/")[-1])
        else:
            require(target.is_file(), f"missing object {key}")
            shutil.copyfile(target, file)
    else:
        remote = f"{store}/{key}"
        pair = [str(file), remote] if upload else [remote, str(file)]
        subprocess.run(["aws", "s3", "cp", *pair, "--only-show-errors"], check=True)


def publish(source, target, expected):
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        staged = Path(temp) / "verified"
        shutil.copyfile(source, staged)
        require(digest(staged) == expected, "file changed during copy")
        os.link(staged, target)


def transfer(record, action):
    validate(record)
    store = storage()
    with tempfile.TemporaryDirectory() as temp:
        pending = []
        for i, row in enumerate(record["files"]):
            path = local(row["path"], ROLES[row["role"]])
            expected = row["sha256"]
            key = f"sha256/{expected}"
            if action == "save":
                require(digest(path) == expected, f"source changed before upload: {row['path']}")
                copy_object(store, key, path, upload=True)
            fetched = Path(temp) / str(i)
            copy_object(store, key, fetched)
            require(digest(fetched) == expected, f"SHA-256 mismatch for {row['path']}")
            if action == "restore":
                if path.exists():
                    require(path.is_file() and digest(path) == expected, f"refusing to replace {row['path']}")
                else:
                    pending.append((fetched, path, expected))
            else:
                fetched.unlink()
        for item in pending:
            publish(*item)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def save(args):
    target = manifest_path(args.run)
    require(not target.exists(), "run already exists; use a fresh name")
    config = local(args.config, "configs/")
    lock = ROOT / "uv.lock"
    require(config.is_file() and lock.is_file() and not lock.is_symlink(), "commit the configuration and uv.lock first")
    require(not git("status", "--porcelain", "--untracked-files=normal"),
            "commit the exact code, configuration and uv.lock before saving")
    git("ls-files", "--error-unmatch", "--", args.config, "uv.lock")
    files = []
    for role, prefix in ROLES.items():
        for name in getattr(args, role):
            path = local(name, prefix)
            require(not git("ls-files", "--", name), f"keep Git-tracked files out of storage: {name}")
            require(path.is_file(), f"expected a regular file: {name}")
            files.append({"role": role, "path": name, "sha256": digest(path)})
    record = {
        "version": 1, "commit": git("rev-parse", "HEAD"),
        "config": args.config, "config_sha256": digest(config),
        "lock_sha256": digest(lock), "files": files,
    }
    transfer(record, "save")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        staged = Path(temp) / "record"
        staged.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.link(staged, target)
    print(f"Verified {target.relative_to(ROOT)}. Update docs/handoff.json and commit both files.")


def read_run(run):
    record = json.loads(manifest_path(run).read_bytes())
    validate(record)
    return record


def status():
    handoff = json.loads(local("docs/handoff.json", "docs/").read_bytes())
    for field in ("goal", "verified", "next"):
        value = handoff[field]
        require(isinstance(value, str) and value.strip(), f"missing handoff field: {field}")
        print(f"{field}: {value}")
    if handoff.get("tracker"):
        print("tracker:", handoff["tracker"])
    run = handoff["run"]
    if run is not None:
        info = read_run(run)
        print(f"run: {run}  commit: {info['commit']}  config: {info['config']}")
        print("Use make resume to restore verified files.")
    return run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("status")
    commands.add_parser("resume")
    for cmd in ("save", "restore", "verify"):
        sub = commands.add_parser(cmd)
        sub.add_argument("run")
        if cmd == "save":
            sub.add_argument("--config", required=True)
            for role in ROLES:
                sub.add_argument(f"--{role}", action="append", default=[])
    args = parser.parse_args()
    if args.action == "status":
        status()
        return
    if args.action == "resume":
        args.run = status()
        require(args.run is not None, "set run in docs/handoff.json before resuming")
        args.action = "restore"
    if args.action == "save":
        save(args)
    else:
        record = read_run(args.run)
        for name, key in ((record["config"], "config_sha256"), ("uv.lock", "lock_sha256")):
            path = ROOT / name
            require(path.is_file() and not path.is_symlink() and digest(path) == record[key],
                    f"{name} differs from run {args.run}. Recover its version from {record['commit']} first")
        transfer(record, args.action)
        print(f"{args.action}: {args.run}, {len(record['files'])} files verified, commit {record['commit']}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        sys.exit(f"Recovery failed: {error}")
