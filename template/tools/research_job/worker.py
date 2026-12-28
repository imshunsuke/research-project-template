"""Node-side protocol, durable job state and the checkpoint API. Standard library only."""

from __future__ import annotations

import contextlib
import datetime as dt
import fcntl
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ENGINE = "tools/research_job/worker.py"
VERSION = 1
LIMIT = 8 * 1024 * 1024
SHA = re.compile("[a-f0-9]{64}")
NAME = re.compile("[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}")
SOURCE = re.compile(r"(?:tools|scripts|src|utils)/(?:[\w-]+/)*[\w-]+\.(?:py|cu|cuh)")
CONFIG = re.compile(r"configs/(?:[\w-]+/)*[\w-]+\.ya?ml")
LIVE = {"queued", "running"}
ACTIONS = {"submit", "resume", "status", "fetch", "cancel"}


def require(value, message):
    if not value:
        raise ValueError(message)


def encode(value):
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
        ensure_ascii=False,
    ).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def describe(raw):
    return {"bytes": len(raw), "sha256": sha(raw)}


def timestamp():
    return dt.datetime.now().astimezone(dt.timezone.utc).isoformat()


def safe(path):
    require(path.resolve() == path and not path.is_symlink(), "refusing a linked path")
    return path


def regular(path):
    require(safe(path).is_file(), f"expected a regular file: {path.name}")
    return path


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic(path, raw):
    safe(path)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        staged = Path(out.name)
        try:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
            os.replace(staged, path)
            sync_dir(path.parent)
        finally:
            staged.unlink(missing_ok=True)


def read_json(path):
    return json.loads(regular(path).read_bytes())


def valid_label(value):
    return isinstance(value, str) and NAME.fullmatch(value) and ".." not in value


def check_job(job):
    required = {"name", "entry", "device", "outputs", "params"}
    optional = {"sources", "inputs", "environment", "versions"}
    require(
        isinstance(job, dict) and required <= job.keys() <= required | optional,
        "check job fields: name, entry, device, outputs, params, sources, inputs, environment, versions",
    )
    require(valid_label(job["name"]), "use a short, portable job name")
    require(job["device"] in ("cpu", "cuda"), "choose cpu or cuda")
    require(
        valid_label(job.get("environment", "system")), "expected a named environment"
    )
    require(isinstance(job["params"], dict), "params must be a mapping")
    outputs = job["outputs"]
    require(
        isinstance(outputs, list)
        and 1 <= len(outputs) <= 256
        and all(map(valid_label, outputs))
        and len(set(outputs)) == len(outputs),
        "declare distinct output filenames",
    )
    inputs = job.get("inputs", {})
    require(
        isinstance(inputs, dict)
        and all(
            valid_label(k) and isinstance(v, str) and SHA.fullmatch(v)
            for k, v in inputs.items()
        ),
        "inputs must map names to SHA-256",
    )
    versions = job.get("versions", {})
    require(
        isinstance(versions, dict)
        and all(
            valid_label(k) and isinstance(v, str) and v for k, v in versions.items()
        ),
        "versions must map names to revision strings",
    )
    sources = job.get("sources", [])
    require(
        isinstance(sources, list) and len(sources) <= 256,
        "sources must be an explicit list",
    )
    paths = [job["entry"], *sources, ENGINE]
    require(
        all(isinstance(p, str) and SOURCE.fullmatch(p) for p in paths)
        and job["entry"].endswith(".py")
        and len(set(paths)) == len(paths),
        "list each Python or CUDA source once, using a Python entry file",
    )
    return paths


def check_plan(plan, run_id):
    require(
        plan["version"] == VERSION and sha(encode(plan)) == run_id,
        "run ID or plan mismatch",
    )
    require(CONFIG.fullmatch(plan["config"]), "expected a YAML file under configs/")
    require(
        set(plan["files"]) == {plan["config"], *check_job(plan["job"])},
        "unexpected file list",
    )
    for row in plan["files"].values():
        check_object(row)


def check_object(row):
    require(
        type(row["bytes"]) is int
        and row["bytes"] >= 0
        and SHA.fullmatch(row["sha256"]),
        "invalid artifact size or SHA-256",
    )


def stream(source, dest=None, *, size=None):
    h = hashlib.sha256()
    total = 0
    while size is None or total < size:
        count = 1024 * 1024 if size is None else min(1024 * 1024, size - total)
        block = source.read(count)
        if not block:
            break
        h.update(block)
        total += len(block)
        if dest is not None:
            dest.write(block)
    require(size is None or total == size, "truncated artifact")
    return {"bytes": total, "sha256": h.hexdigest()}


def verify_file(path, row):
    check_object(row)
    with regular(path).open("rb") as f:
        require(stream(f) == row, f"artifact digest mismatch: {path.name}")
    return path


def publish(store, path):
    info = regular(path).stat()
    require(info.st_nlink == 1, "use an independent artifact file")
    objects = safe(store / "sha256")
    objects.mkdir(exist_ok=True)
    require(
        shutil.disk_usage(objects).free > info.st_size + 64 * 1024**2,
        "insufficient free space",
    )
    with tempfile.NamedTemporaryFile(dir=objects, delete=False) as out:
        staged = Path(out.name)
        try:
            with path.open("rb") as source:
                row = stream(source, out)
            out.flush()
            os.fsync(out.fileno())
            require(
                (info.st_size, info.st_mtime_ns)
                == (row["bytes"], path.stat().st_mtime_ns),
                "artifact changed while publishing",
            )
            target = safe(objects / row["sha256"])
            staged.chmod(0o400)
            with contextlib.suppress(FileExistsError):
                os.link(staged, target)
            verify_file(target, row)
            sync_dir(objects)
            return row
        finally:
            staged.unlink(missing_ok=True)


def obj(store, row):
    check_object(row)
    return verify_file(store / "sha256" / row["sha256"], row)


@contextlib.contextmanager
def lock(path, *, blocking=True):
    with safe(path).open("a+b") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        yield


def busy(path):
    try:
        with lock(path, blocking=False):
            return False
    except BlockingIOError:
        return True


def update(folder, state, **changes):
    state.update(changes, updated=timestamp())
    atomic(
        folder / "state.json", encode({"state": state, "sha256": sha(encode(state))})
    )


def transition(folder, state, status):
    if state["attempts"]:
        attempt = state["attempts"][-1]
        attempt["status"] = status
        if status not in LIVE:
            attempt["ended"] = timestamp()
    update(folder, state, status=status)


class Job:
    """Research entry functions receive this object and write only into work."""

    def __init__(self, folder, plan, state, work):
        self._folder = folder
        self._state = state
        self._store = folder.parent.parent
        self.work = work
        self.source = folder / "source"
        self.run_id = folder.name
        self.attempt = len(state["attempts"])
        spec = plan["job"]
        self.params = spec["params"]
        self.device = spec["device"]
        self.inputs = {}
        for key, digest in spec.get("inputs", {}).items():
            path = regular(self._store / "sha256" / digest)
            self.inputs[key] = verify_file(
                path, {"bytes": path.stat().st_size, "sha256": digest}
            )
        last = state["checkpoint"]
        self.step = last["step"] if last else 0
        self.previous = obj(self._store, last["object"]) if last else None

    def checkpoint(self, step, path):
        require(
            type(step) is int and step > self.step, "checkpoint steps must increase"
        )
        require(path.parent == self.work, "write the checkpoint in job.work")
        row = {
            "step": step,
            "object": publish(self._store, path),
            "attempt": self.attempt,
        }
        history = self._folder / "checkpoints"
        atomic(history / f"{step}-{row['object']['sha256']}.json", encode(row))
        update(self._folder, self._state, checkpoint=row)
        self.step = step


def engine(folder, run_id):
    plan = read_json(folder / "plan.json")
    check_plan(plan, run_id)
    for name, row in plan["files"].items():
        verify_file(folder / "source" / name, row)
    return plan


def install(store, request):
    run_id = request["run"]
    plan, files = request["plan"], request["files"]
    check_plan(plan, run_id)
    require(files.keys() == plan["files"].keys(), "missing or extra source")
    require(
        plan["files"][ENGINE] == describe(Path(__file__).read_bytes()),
        "worker version changed",
    )
    runs = store / "runs"
    with tempfile.TemporaryDirectory(dir=runs) as tmp:
        staged = Path(tmp) / "run"
        staged.mkdir()
        (staged / "checkpoints").mkdir()
        for name, text in files.items():
            raw = text.encode()
            require(plan["files"][name] == describe(raw), f"source mismatch: {name}")
            path = staged / "source" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic(path, raw)
            path.chmod(0o400)
        atomic(staged / "plan.json", encode(plan))
        update(staged, {}, run=run_id, status="ready", attempts=[], checkpoint=None)
        engine(staged, run_id)
        staged.rename(runs / run_id)
        sync_dir(runs)


def unit(folder):
    return f"research-{folder.name}.service"


def systemd(*args, check=True):
    runtime = Path("/run/user") / str(os.getuid())
    require((runtime / "bus").is_socket(), "user service manager unavailable")
    return subprocess.run(
        args,
        check=check,
        capture_output=True,
        text=True,
        timeout=30,
        env={
            "PATH": "/usr/bin:/bin",
            "HOME": str(Path.home()),
            "XDG_RUNTIME_DIR": str(runtime),
        },
    )


def require_manager():
    lingering = systemd(
        "loginctl", "show-user", str(os.getuid()), "-p", "Linger", "--value"
    )
    require(
        lingering.stdout.strip() == "yes",
        "ask the node owner to enable lingering for this account",
    )


def schedule(folder, cmd):
    systemd(
        "systemd-run",
        "--user",
        "--quiet",
        "--collect",
        "--unit",
        unit(folder),
        "--property=Type=exec",
        "--property=Nice=15",
        "--property=IOSchedulingClass=idle",
        "--property=UMask=0077",
        "--property=KillMode=control-group",
        "--",
        *cmd,
    )


def active(folder):
    result = systemd(
        "systemctl", "--user", "show", unit(folder), "-p", "ActiveState", "--value"
    )
    return result.stdout.strip() not in ("inactive", "failed")


def gpu():
    def query(flag):
        return subprocess.check_output(
            ["nvidia-smi", flag, "--format=csv,noheader,nounits"], text=True, timeout=10
        ).strip()

    line = query(
        "--query-gpu=uuid,name,driver_version,utilization.gpu,temperature.gpu"
    ).splitlines()[0]
    uid, model, version, util, temperature = [x.strip() for x in line.split(",")]
    require(int(util) == 0 and 0 < int(temperature) < 80, "GPU is busy or hot")
    require(
        uid not in query("--query-compute-apps=gpu_uuid").splitlines(),
        "GPU already in use",
    )
    os.environ["CUDA_VISIBLE_DEVICES"] = uid
    return {"model": model, "driver": version}


def clean_env():
    return {
        "HOME": str(Path.home()),
        "PATH": "/usr/local/cuda/bin:/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "CUDA_VISIBLE_DEVICES": "",
        "CUDA_CACHE_DISABLE": "1",
    }


def environment(spec):
    packages = sorted(
        (d.metadata.get("Name", ""), d.version)
        for d in importlib.metadata.distributions()
    )
    info = {
        "python": platform.python_version(),
        "machine": platform.machine(),
        "packages_sha256": sha(encode(packages)),
        "environment": spec.get("environment", "system"),
    }
    if spec["device"] == "cuda":
        info["gpu"] = gpu()
    return info


def load_entry(path):
    spec = importlib.util.spec_from_file_location(
        "research_entry", path, submodule_search_locations=[str(path.parent)]
    )
    if spec is None or spec.loader is None:
        raise ValueError("expected an importable Python entry")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.run


def execute(folder, attempt):
    os.umask(0o077)
    environment_vars = clean_env()
    os.environ.clear()
    os.environ.update(environment_vars)
    with lock(folder / "execution.lock", blocking=False):
        state = state_of(folder)
        require(
            state["status"] == "queued" and len(state["attempts"]) == attempt,
            "stale worker launch",
        )
        home = folder / f"attempt-{attempt}"
        try:
            home.mkdir()
            with (home / "run.log").open("xb") as log:
                os.dup2(log.fileno(), 1)
                os.dup2(log.fileno(), 2)
            plan = engine(folder, folder.name)
            spec = plan["job"]
            device_lock = (
                lock(folder.parent.parent / "cuda.lock", blocking=False)
                if spec["device"] == "cuda"
                else contextlib.nullcontext()
            )
            with device_lock, tempfile.TemporaryDirectory(dir=home) as work:
                runtime = environment(spec)
                require(
                    runtime == state.get("runtime", runtime),
                    "runtime changed since the first attempt",
                )
                state["runtime"] = runtime
                transition(folder, state, "running")
                job = Job(folder, plan, state, Path(work))
                os.chdir(job.source)
                load_entry(job.source / spec["entry"])(job)
                engine(folder, folder.name)
                state["outputs"] = {
                    name: publish(folder.parent.parent, job.work / name)
                    for name in spec["outputs"]
                }
            transition(folder, state, "succeeded")
        except BaseException as exc:
            state.pop("outputs", None)
            state["attempts"][-1]["error"] = type(exc).__name__
            transition(folder, state, "failed")
            raise


def state_of(folder):
    raw = read_json(folder / "state.json")
    require(raw["sha256"] == sha(encode(raw["state"])), "state digest mismatch")
    state = raw["state"]
    require(state["run"] == folder.name, "unexpected run state")
    return state


def current(folder):
    state = state_of(folder)
    if state["status"] in LIVE and not busy(folder / "execution.lock"):
        if state["backend"] == "systemd" and active(folder):
            return state
        with lock(folder / "execution.lock"):
            state = state_of(folder)
            if state["status"] in LIVE:
                transition(folder, state, "interrupted")
    return state


def launch(folder, plan, state, backend):
    require(
        shutil.disk_usage(folder).free > 256 * 1024**2,
        "less than 256 MiB free on compute node",
    )
    env = plan["job"].get("environment", "system")
    interpreter = (
        Path(sys.executable)
        if env == "system"
        else (Path.home() / ".local/share/research-envs" / env / "bin/python")
    )
    require(
        interpreter.is_file() and os.access(interpreter, os.X_OK),
        "missing node Python environment",
    )
    last = state["checkpoint"]
    if last:
        obj(folder.parent.parent, last["object"])
    if backend == "systemd":
        require_manager()
    number = len(state["attempts"]) + 1
    state["attempts"].append(
        {
            "attempt": number,
            "started": timestamp(),
            "from_step": last["step"] if last else 0,
        }
    )
    state["backend"] = backend
    transition(folder, state, "queued")
    cmd = [
        str(interpreter),
        "-I",
        "-B",
        str(folder / "source" / ENGINE),
        str(folder),
        str(number),
    ]
    if backend == "systemd":
        try:
            schedule(folder, cmd)
        except Exception:
            current(folder)
            raise
    else:
        subprocess.run(cmd, env=clean_env(), check=False, stdin=subprocess.DEVNULL)
    return current(folder)


def dispatch(store, request, backend):
    run_id, action = request["run"], request["action"]
    require(SHA.fullmatch(run_id) and action in ACTIONS, "invalid job operation")
    runs = safe(store / "runs")
    runs.mkdir(exist_ok=True)
    folder = safe(runs / run_id)
    with lock(runs / f"{run_id}.lock"):
        if not folder.exists():
            require(action == "submit", "unknown run ID")
            install(store, request)
        plan = engine(folder, run_id)
        state = current(folder)
        status = state["status"]
        if action == "submit" and status == "ready":
            state = launch(folder, plan, state, backend)
        elif action == "resume" and status not in LIVE | {"succeeded"}:
            require(
                state["checkpoint"] or request.get("from_start") is True,
                "no checkpoint, explicitly request --from-start or use a new job name",
            )
            state = launch(folder, plan, state, backend)
        elif action == "cancel" and status in LIVE:
            require(
                state["backend"] == "systemd",
                "interrupt the foreground process directly",
            )
            systemd("systemctl", "--user", "stop", unit(folder))
            state = state_of(folder)
            if state["status"] in LIVE:
                transition(folder, state, "cancelled")
        if action == "fetch":
            require(
                state["status"] == "succeeded",
                "run is not complete: " + state["status"],
            )
        return {"plan": plan, "state": state}


def artifacts(receipt, include_checkpoint):
    plan, state = receipt["plan"], receipt["state"]
    require(
        state["status"] == "succeeded"
        and set(state["outputs"]) == set(plan["job"]["outputs"]),
        "missing or unexpected results",
    )
    files = {f"outputs/{name}": row for name, row in state["outputs"].items()}
    files["config.yaml"] = plan["files"][plan["config"]]
    if include_checkpoint:
        require(state["checkpoint"], "job did not save a checkpoint")
        files["checkpoint"] = state["checkpoint"]["object"]
    for path, row in sorted(files.items()):
        check_object(row)
        yield path, row


def private_store(store):
    safe(store)
    store.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = store.stat()
    require(
        info.st_uid == os.getuid() and not info.st_mode & 0o077,
        "use a private job store, owned by you with mode 0700",
    )
    return store


def serve():
    os.umask(0o077)
    payload = sys.stdin.buffer.read(LIMIT + 1)
    require(len(payload) <= LIMIT, "request too large")
    request = json.loads(payload)
    backend = request["backend"]
    require(backend in ("systemd", "local"), "unsupported execution backend")
    store = private_store(
        Path(request["store"])
        if "store" in request
        else Path.home() / ".local/share/research-jobs"
    )
    receipt = dispatch(store, request, backend)
    data = encode(receipt)
    require(len(data) <= LIMIT, "job receipt too large")
    sys.stdout.buffer.write(data + b"\n")
    if request["action"] == "fetch":
        for name, row in artifacts(receipt, request["checkpoint"]):
            if name == "config.yaml":
                path = regular(
                    store
                    / "runs"
                    / request["run"]
                    / "source"
                    / receipt["plan"]["config"]
                )
            else:
                path = regular(store / "sha256" / row["sha256"])
            with path.open("rb") as src:
                require(
                    stream(src, sys.stdout.buffer) == row,
                    "stored result digest mismatch",
                )


if __name__ == "__main__":
    try:
        if len(sys.argv) == 3:
            execute(Path(sys.argv[1]), int(sys.argv[2]))
        else:
            serve()
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        subprocess.SubprocessError,
    ) as error:
        sys.exit(f"Research job failed: {error}")
