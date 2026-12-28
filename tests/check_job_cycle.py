"""Exercise the generated Make targets from two separate project checkouts."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import yaml


def check(valid, reason):
    if not valid:
        raise ValueError(reason)


def exercise(base):
    first = base / "empty-project"
    second = base / "fresh checkout"
    target = "systemd" if os.environ.get("RESEARCH_TEST_SYSTEMD") == "1" else "local"
    config = first / "configs/research-job.yaml"
    original = config.read_bytes()
    spec = yaml.safe_load(original)
    if target == "systemd":
        spec["params"].update(steps=24, delay_seconds=0.5)
    spec["name"] = "job-" + os.urandom(8).hex()
    home = base / "fetch-home"
    home.mkdir(mode=0o700)
    env = {
        **os.environ,
        "RESEARCH_STORE": str(base / "private-store"),
        "JOB_TARGET": target,
        "PYTHON": str(sys.executable),
        "PYTHONDONTWRITEBYTECODE": "1",
    }

    def invoke(root, verb, job=""):
        options = {**env, "RUN": job}
        if verb in ("fetch", "verify"):
            options["HOME"] = str(home)
        data = subprocess.check_output(
            ["make", "--no-print-directory", f"job-{verb}"],
            cwd=root,
            env=options,
            text=True,
            timeout=90,
        )
        return json.loads(data)

    def until(job, accept):
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            state = invoke(second, "status", job)
            if accept(state):
                return state
            check(state["status"] in ("queued", "running"), f"unexpected state {state}")
            time.sleep(0.25)
        raise TimeoutError("the test job did not progress")

    try:
        config.write_text(yaml.safe_dump(spec))
        job = invoke(first, "plan")["run"]
        submitted = invoke(first, "submit")
        check(submitted["run"] == job, "changed job identity")
        duplicate = invoke(first, "submit")
        check(len(duplicate["attempts"]) == 1, "duplicate submission")
        if target == "systemd":
            check(
                submitted["status"] in ("running", "queued"),
                "submission did not detach",
            )
            until(job, lambda state: state["checkpoint"] is not None)
            stopped = invoke(second, "cancel", job)
            check(stopped["status"] == "cancelled", "cancel did not stop the user unit")
            cursor = stopped["checkpoint"]["step"]
            restarted = invoke(second, "resume", job)
            check(
                restarted["attempts"][-1]["from_step"] == cursor > 0, "lost checkpoint"
            )
            print("Resumed a detached service from step", cursor, flush=True)
        final = until(job, lambda state: state["status"] == "succeeded")
        expected = 2 if target == "systemd" else 1
        check(len(final["attempts"]) == expected, "wrong attempt count")
        fetched = invoke(second, "fetch", job)
        verified = invoke(second, "verify", job)
        check(verified == fetched, "second verification changed the receipt")
        check(fetched["receipt_sha256"] == final["receipt_sha256"], "wrong receipt")
        directory = Path(verified["dest"])
        check(
            (directory / "config.yaml").read_bytes() == config.read_bytes(),
            "wrong YAML",
        )
        total = json.loads((directory / "outputs/metrics.json").read_bytes())
        n = spec["params"]["steps"] * spec["params"]["batch_size"]
        check(
            total == {"n": n, "sum_squares": sum(i * i for i in range(1, n + 1))},
            "wrong result",
        )
        print("Independent job readback", target, job, total)
    finally:
        config.write_bytes(original)
    for clone in (first, second):
        check(
            not subprocess.check_output(["git", "status", "--porcelain"], cwd=clone),
            "checkout changed",
        )


if __name__ == "__main__":
    exercise(Path(sys.argv[1]).resolve())
