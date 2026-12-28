"""Small, deterministic integer workload with a resumable cursor."""

import json
import subprocess
import time


def run(job):
    options = job.params
    steps, batch = options["steps"], options["batch_size"]
    every, delay = options["checkpoint_every"], options["delay_seconds"]
    if not all(type(value) is int and value > 0 for value in (steps, batch, every)):
        raise ValueError("use positive integer step, batch and checkpoint sizes")
    if steps * batch > 2_000_000 or delay < 0:
        raise ValueError(
            "example requires at most two million terms and a nonnegative delay"
        )
    total = 0
    if job.previous:
        saved = json.loads(job.previous.read_bytes())
        if saved["step"] != job.step or saved["run"] != job.run_id:
            raise ValueError("wrong checkpoint")
        total = saved["total"]
    if job.device == "cuda":
        binary = job.work / "squares"
        subprocess.run(
            [
                "nvcc",
                "-O2",
                "-arch=native",
                str(job.source / "tools/research_job/example.cu"),
                "-o",
                str(binary),
            ],
            check=True,
            timeout=120,
        )
    for step in range(job.step + 1, steps + 1):
        if delay:
            time.sleep(delay)
        start, end = (step - 1) * batch + 1, step * batch
        if job.device == "cuda":
            total += int(
                subprocess.check_output([str(binary), str(start), str(end)], timeout=60)
            )
        else:
            total += sum(i * i for i in range(start, end + 1))
        if step % every == 0 or step == steps:
            checkpoint = job.work / "cursor.json"
            checkpoint.write_text(
                json.dumps({"step": step, "run": job.run_id, "total": total})
            )
            job.checkpoint(step, checkpoint)
    n = steps * batch
    if total != n * (n + 1) * (2 * n + 1) // 6:
        raise ValueError("sum does not match the independent closed form")
    (job.work / "metrics.json").write_text(
        json.dumps({"n": n, "sum_squares": total}) + "\n"
    )
