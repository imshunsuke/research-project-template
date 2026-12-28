"""Submit a frozen research job, resume it by ID or retrieve verified results."""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

from . import ssh, worker

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = "configs/research-job.yaml"
DEPENDENCIES = (
    "uv.lock",
    "pyproject.toml",
    "requirements.txt",
    "poetry.lock",
    "environment.yml",
)
PRIVATE = re.compile(
    r"(?:^|_)(?:password|passwd|secret|token|api_?key|private_key|credentials?|authorization)$",
    re.IGNORECASE,
)


class Loader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        data = super().construct_mapping(node, deep)
        worker.require(len(data) == len(node.value), "duplicate YAML key")
        return data


def portable(value, depth=0):
    worker.require(depth <= 24, "excessive YAML nesting")
    if isinstance(value, dict):
        for key, child in value.items():
            worker.require(
                isinstance(key, str) and not PRIVATE.search(key.replace("-", "_")),
                "use string YAML keys and keep credentials out of jobs",
            )
            portable(child, depth + 1)
    elif isinstance(value, list):
        for child in value:
            portable(child, depth + 1)
    elif isinstance(value, str):
        worker.require(
            not re.search(
                r"://[^/\s]+@|-----BEGIN .*PRIVATE KEY|tskey-|gh[pousr]_|sk-(?:proj-)?[A-Za-z0-9_-]{24}",
                value,
            ),
            "do not put credentials in the job definition",
        )
    else:
        worker.require(
            value is None or isinstance(value, (int, float)) and math.isfinite(value),
            "use finite JSON values in YAML",
        )


def git(*args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", "--literal-pathspecs", *args],
        cwd=ROOT,
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_OPTIONAL_LOCKS": "0"},
    )


def head(config):
    changes = git(
        "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames"
    )
    worker.require(
        all(
            row[:2] in (b"??", b" M", b"M ", b"A ") and row[3:] == config.encode()
            for row in changes.split(b"\0")
            if row
        ),
        "commit the job code and other changes first. Only the selected YAML may differ",
    )
    return git("rev-parse", "HEAD").decode().strip()


def committed(commit, name):
    path = worker.regular(ROOT / name)
    meta = git("ls-tree", "-z", commit, "--", name)
    worker.require(
        meta.startswith((b"100644 blob ", b"100755 blob ")),
        f"commit a regular file first: {name}",
    )
    data = git("cat-file", "blob", f"{commit}:{name}")
    worker.require(
        not data.startswith(b"version https://git-lfs.github.com/spec/")
        and path.read_bytes() == data,
        f"changed file or unresolved LFS object: {name}",
    )
    return data


def build(config):
    worker.require(worker.CONFIG.fullmatch(config), "choose a YAML file under configs/")
    config_path = worker.regular(ROOT / config)
    commit = head(config)
    worker.require(
        not git(
            "ls-files", "--others", "--ignored", "--exclude-standard", "--", config
        ),
        "choose a non-ignored configuration without private settings",
    )
    worker.require(
        config_path.stat().st_size <= 256 * 1024, "configuration exceeds 256 KiB"
    )
    raw = config_path.read_bytes()
    worker.require(
        not any(
            isinstance(token, yaml.tokens.AliasToken)
            for token in yaml.scan(raw, Loader=Loader)
        ),
        "use explicit YAML values without aliases",
    )
    job = yaml.load(raw, Loader=Loader)
    portable(job)
    names = worker.check_job(job)
    files = {config: raw}
    for name in names:
        worker.require(
            worker.regular(ROOT / name).stat().st_size <= 1024**2,
            "stage large inputs separately by digest",
        )
        files[name] = committed(commit, name)
    template = yaml.safe_load(committed(commit, ".copier-answers.yml"))["_commit"]
    worker.require(
        re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", template),
        "pin the full Copier commit",
    )
    plan = {
        "version": worker.VERSION,
        "commit": commit,
        "template": template,
        "config": config,
        "job": job,
        "files": {n: worker.describe(b) for n, b in files.items()},
        "dependencies": {
            n: worker.sha(committed(commit, n))
            for n in DEPENDENCIES
            if (ROOT / n).exists()
        },
    }
    run_id = worker.sha(worker.encode(plan))
    worker.check_plan(plan, run_id)
    worker.require(
        head(config) == commit and config_path.read_bytes() == raw,
        "checkout changed during packaging",
    )
    return {
        "run": run_id,
        "plan": plan,
        "files": {n: b.decode("utf-8") for n, b in files.items()},
    }


def storage():
    configured = os.getenv("RESEARCH_STORE")
    if configured:
        root = Path(configured)
        worker.require(
            root.is_absolute() and not root.resolve().is_relative_to(ROOT),
            "jobs require a private absolute directory outside Git on the node",
        )
        return worker.safe(root)
    return Path.home() / ".local/share/research-jobs"


@contextlib.contextmanager
def connection(args, request):
    is_ssh = args.target == "ssh"
    request["backend"] = "local" if args.target == "local" else "systemd"
    if not is_ssh:
        request["store"] = str(storage())
    payload = worker.encode(request)
    worker.require(len(payload) <= worker.LIMIT, "reduce the job package below 8 MiB")
    code = worker.regular(ROOT / worker.ENGINE).read_bytes()
    with contextlib.ExitStack() as stack:
        if is_ssh:
            verb = {"submit": "start detached", "resume": "resume detached"}.get(
                args.action, args.action
            )
            purpose = f"job {verb} {request['run'][:16]}"
            cmd, env = stack.enter_context(
                ssh.session(minutes=args.minutes, purpose=purpose)
            )
            cmd.append(ssh.bootstrap(code, worker.LIMIT))
            payload = code + payload
        else:
            cmd = [sys.executable, "-I", "-B", str(ROOT / worker.ENGINE)]
            env = worker.clean_env()
        with subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env
        ) as proc:
            try:
                if proc.stdin is None or proc.stdout is None:
                    raise RuntimeError("job transport has no pipes")
                proc.stdin.write(payload)
                proc.stdin.close()
                header = proc.stdout.readline(worker.LIMIT + 2)
                worker.require(
                    header.endswith(b"\n") and len(header) <= worker.LIMIT + 1,
                    "no complete receipt. Check status by run ID before resubmitting",
                )
                receipt = json.loads(header)
                check_receipt(receipt, request["run"])
                yield receipt, proc.stdout
                worker.require(not proc.stdout.read(1), "unexpected data after result")
                worker.require(proc.wait() == 0, "compute connection failed")
            finally:
                if proc.poll() is None:
                    proc.terminate()


def check_receipt(receipt, run_id):
    worker.check_plan(receipt["plan"], run_id)
    state = receipt["state"]
    worker.require(
        state["run"] == run_id
        and state["status"]
        in worker.LIVE | {"succeeded", "failed", "cancelled", "interrupted", "ready"},
        "wrong job receipt",
    )


def verify(directory, run_id, expected=None):
    record = worker.read_json(directory / "receipt.json")
    download_hash = record.pop("download_sha256")
    worker.require(
        download_hash == worker.sha(worker.encode(record))
        and set(record) == {"receipt", "checkpoint", "sha256"}
        and isinstance(record["checkpoint"], bool),
        "download manifest mismatch",
    )
    receipt = record["receipt"]
    digest = worker.sha(worker.encode(receipt))
    worker.require(
        digest == record["sha256"] and (expected is None or digest == expected),
        "receipt digest mismatch",
    )
    check_receipt(receipt, run_id)
    names = {"receipt.json"}
    for name, row in worker.artifacts(receipt, record["checkpoint"]):
        worker.verify_file(directory / name, row)
        names.add(name)
    actual = set()
    for p in directory.rglob("*"):
        worker.safe(p)
        if p.is_dir():
            worker.require(p == directory / "outputs", "unexpected result directory")
        else:
            actual.add(p.relative_to(directory).as_posix())
    worker.require(names == actual, "unexpected files in download")
    return receipt


def fetch(args, request, target):
    worker.require(
        not target.exists(), "choose a new destination or verify the existing one"
    )
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp) / "result"
        stage.mkdir(mode=0o700)
        with connection(args, request) as (receipt, source):
            fingerprint = worker.sha(worker.encode(receipt))
            worker.require(
                not args.receipt_sha256 or args.receipt_sha256 == fingerprint,
                "unexpected result receipt",
            )
            for name, row in worker.artifacts(receipt, args.checkpoint):
                path = stage / name
                path.parent.mkdir(exist_ok=True)
                with path.open("xb") as f:
                    got = worker.stream(source, f, size=row["bytes"])
                    worker.require(got == row, f"artifact digest mismatch: {name}")
                    f.flush()
                    os.fsync(f.fileno())
        record = {
            "receipt": receipt,
            "checkpoint": args.checkpoint,
            "sha256": fingerprint,
        }
        record["download_sha256"] = worker.sha(worker.encode(record))
        worker.atomic(stage / "receipt.json", worker.encode(record))
        worker.sync_dir(stage / "outputs")
        verify(stage, request["run"], fingerprint)
        with worker.lock(target.parent / ".research-fetch.lock"):
            worker.require(
                not target.exists() and not target.is_symlink(),
                "destination appeared during fetch",
            )
            stage.rename(target)
            worker.sync_dir(target.parent)
    return receipt


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    commands.add_parser(
        "probe", help="check the pinned host without requesting a login"
    )
    stage = commands.add_parser(
        "stage", help="import one regular input on this node and print its digest"
    )
    stage.add_argument("path", type=Path)
    for action in sorted(worker.ACTIONS | {"plan", "verify"}):
        sub = commands.add_parser(action)
        if action in ("plan", "submit"):
            sub.add_argument("--config", default=DEFAULT)
        else:
            sub.add_argument(
                "--run", required=True, help="full run ID printed by plan or submit"
            )
        if action in worker.ACTIONS:
            sub.add_argument(
                "--target", choices=("ssh", "systemd", "local"), default="ssh"
            )
            sub.add_argument(
                "--minutes",
                type=int,
                default=2,
                help="SSH lease only, independent of job duration",
            )
        if action in ("fetch", "verify"):
            sub.add_argument("--dest", type=Path)
            sub.add_argument(
                "--receipt-sha256", help="check the digest saved at completion"
            )
        if action == "resume":
            sub.add_argument(
                "--from-start",
                action="store_true",
                help="allow recovery if no checkpoint exists",
            )
        if action == "fetch":
            sub.add_argument(
                "--checkpoint",
                action="store_true",
                help="also download the final checkpoint",
            )
    return cli


def main():
    os.umask(0o077)
    args = parser().parse_args()
    if args.action == "probe":
        ssh.probe()
        return
    if args.action == "stage":
        node_store = worker.private_store(storage())
        path = worker.regular(args.path.absolute())
        worker.require(
            not path.is_relative_to(node_store), "input already inside the store"
        )
        print(json.dumps(worker.publish(node_store, path), sort_keys=True))
        return
    request = (
        build(args.config) if args.action in ("submit", "plan") else {"run": args.run}
    )
    run_id = request["run"]
    worker.require(worker.SHA.fullmatch(run_id), "use the full run ID")
    if args.action == "plan":
        print(
            json.dumps(
                {"run": run_id, "plan": request["plan"]}, indent=2, ensure_ascii=False
            )
        )
        return
    request["action"] = args.action
    if args.action == "resume":
        request["from_start"] = args.from_start
    if args.action == "submit":
        print(f"Run ID: {run_id}", file=sys.stderr, flush=True)
    extra = {}
    if args.action in ("fetch", "verify"):
        path = args.dest or Path.home() / ".local/share/research-results" / run_id
        target = worker.safe(path.absolute())
        worker.require(
            not target.is_relative_to(ROOT),
            "choose a results directory outside the repository",
        )
        extra["dest"] = str(target)
        if args.action == "fetch":
            request["checkpoint"] = args.checkpoint
            receipt = fetch(args, request, target)
        else:
            receipt = verify(target, run_id, args.receipt_sha256)
    else:
        with connection(args, request) as (receipt, _):
            pass
    state = receipt["state"]
    if state["status"] == "succeeded":
        extra["receipt_sha256"] = worker.sha(worker.encode(receipt))
    print(json.dumps({**state, **extra}, ensure_ascii=False, sort_keys=True))
    if args.action in ("submit", "resume") and state["status"] in (
        "interrupted",
        "failed",
        "cancelled",
    ):
        sys.exit(2)


def run_cli():
    try:
        main()
    except (yaml.YAMLError, RecursionError):
        sys.exit("Job command failed: check YAML syntax and nesting")
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        OverflowError,
        subprocess.SubprocessError,
    ) as exc:
        sys.exit(f"Job command failed: {exc}")
