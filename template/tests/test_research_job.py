import base64
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml
from tools.research_job import client, ssh, worker

ROOT = Path(__file__).resolve().parents[1]
ENTRY = "tools/research_job/example.py"
SOURCES = (
    worker.ENGINE,
    ENTRY,
    "tools/research_job/example.cu",
    "tools/research_job/__init__.py",
    "tools/research_job/__main__.py",
    "tools/research_job/client.py",
    "tools/research_job/ssh.py",
)
INTERRUPT = """
import os, signal

def run(job):
    if job.attempt == 1:
        cursor = job.work / "cursor"
        cursor.write_bytes(b"41")
        job.checkpoint(7, cursor)
        os.kill(os.getpid(), signal.SIGKILL)
    assert job.step == 7
    value = int(job.previous.read_bytes()) + 1
    (job.work / "metrics.json").write_text(str(value))
"""


def git(root, *args):
    return subprocess.check_output(
        [
            "git",
            "-c",
            "user.name=Research Test",
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        cwd=root,
        text=True,
        env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
    ).strip()


class JobTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.project = self.base / "test project"
        self.store = self.base / "store"
        self.env = {
            **os.environ,
            "RESEARCH_STORE": str(self.store),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        for var in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE", "PYTHONPATH"):
            self.env.pop(var, None)
        self.config = self.project / client.DEFAULT
        self.destination = self.base / "result"
        for name in (*SOURCES, client.DEFAULT):
            path = self.project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, path)
        (self.project / "tools/__init__.py").touch()
        (self.project / "uv.lock").write_text("version = 1\n")
        (self.project / ".copier-answers.yml").write_text("_commit: " + "a" * 40 + "\n")
        git(self.project, "init", "-q", "-b", "test")
        self.commit()

    def commit(self):
        git(self.project, "add", "--all")
        git(self.project, "commit", "-qm", "Pin inputs")
        return git(self.project, "rev-parse", "HEAD")

    def command(self, action, *opts, code=0, message=None):
        cli = [sys.executable, "-B", "-m", "tools.research_job", action, *opts]
        if action in worker.ACTIONS:
            cli.extend(["--target", "local"])
        result = subprocess.run(
            cli,
            env=self.env,
            cwd=self.project,
            text=True,
            capture_output=True,
            check=False,
            timeout=40,
        )
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        if message:
            self.assertIn(message, result.stderr)
        return json.loads(result.stdout) if result.stdout else None

    def change(self, **options):
        spec = yaml.safe_load(self.config.read_bytes())
        spec.update(options)
        self.config.write_text(yaml.safe_dump(spec))

    def fetch(self, run_id, *extra, **kwargs):
        return self.command(
            "fetch", "--run", run_id, "--dest", str(self.destination), *extra, **kwargs
        )

    def interrupt(self):
        (self.project / ENTRY).write_text(INTERRUPT)
        self.commit()
        a = self.command("submit", code=2)
        self.assertEqual(a["status"], "interrupted")
        self.assertEqual(a["checkpoint"]["step"], 7)
        return a

    def test_download_in_new_checkout_and_refuse_overwrite(self):
        planned = self.command("plan")
        self.assertFalse(self.store.exists())
        self.assertEqual(
            planned["plan"]["commit"], git(self.project, "rev-parse", "HEAD")
        )
        self.assertEqual(planned["plan"]["template"], "a" * 40)
        self.assertEqual(
            planned["plan"]["dependencies"]["uv.lock"],
            worker.sha((self.project / "uv.lock").read_bytes()),
        )
        result = self.command("submit")
        run = result["run"]
        self.assertEqual(run, planned["run"])
        self.assertEqual(self.command("submit"), result)
        self.assertEqual(len(result["attempts"]), 1)
        new = self.base / "fresh"
        git(self.base, "clone", "-q", "--no-local", str(self.project), str(new))
        self.project = new
        self.assertEqual(self.command("resume", "--run", run), result)
        self.fetch(run, "--checkpoint", "--receipt-sha256", result["receipt_sha256"])
        out = self.destination / "outputs/metrics.json"
        self.assertEqual(
            json.loads(out.read_text()), {"n": 2048, "sum_squares": 2865409024}
        )
        self.assertEqual(
            (self.destination / "config.yaml").read_bytes(), self.config.read_bytes()
        )
        self.assertEqual(
            json.loads((self.destination / "checkpoint").read_bytes())["step"], 8
        )
        self.assertEqual(git(new, "status", "--porcelain"), "")
        self.fetch(run, code=1, message="new destination")
        self.command("verify", "--run", run, "--dest", str(self.destination))
        out.write_bytes(b"other")
        self.command(
            "verify",
            "--run",
            run,
            "--dest",
            str(self.destination),
            code=1,
            message="digest mismatch",
        )

    def test_process_death_resume_from_frozen_code(self):
        result = self.interrupt()
        run = result["run"]
        self.fetch(run, code=1, message="not complete")
        self.assertFalse(self.destination.exists())
        self.assertEqual(self.command("submit", code=2), result)
        (self.project / ENTRY).write_text('raise AssertionError("wrong revision")')
        self.commit()
        self.assertNotEqual(self.command("plan")["run"], run)
        status = self.command("resume", "--run", run)
        self.assertEqual([a["from_step"] for a in status["attempts"]], [0, 7])
        self.assertEqual(
            [a["status"] for a in status["attempts"]], ["interrupted", "succeeded"]
        )
        self.fetch(run)
        self.assertEqual(
            (self.destination / "outputs/metrics.json").read_bytes(), b"42"
        )
        self.assertFalse((self.destination / "checkpoint").exists())

    def test_detect_removed_checkpoint_and_modified_download_policy(self):
        run = self.command("submit")["run"]
        self.fetch(run, "--checkpoint")
        manifest = self.destination / "receipt.json"
        record = json.loads(manifest.read_bytes())
        record["checkpoint"] = False
        manifest.write_text(json.dumps(record))
        (self.destination / "checkpoint").unlink()
        self.command(
            "verify",
            "--run",
            run,
            "--dest",
            str(self.destination),
            code=1,
            message="download manifest mismatch",
        )

    def test_stage_is_local_content_addressed_and_never_changes_input(self):
        data = self.base / "input"
        data.write_bytes(b"sample")
        expected = worker.describe(b"sample")
        for _ in range(2):
            self.assertEqual(self.command("stage", str(data)), expected)
        data.write_bytes(b"new sample")
        self.assertEqual(
            (self.store / "sha256" / expected["sha256"]).read_bytes(), b"sample"
        )
        self.assertEqual(data.read_bytes(), b"new sample")
        self.assertFalse((self.store / "runs").exists())

    def test_queued_job_needs_a_manager_before_recording_an_attempt(self):
        plan = self.command("plan")
        folder = self.base / "not-running"
        folder.mkdir()
        state = {"attempts": [], "checkpoint": None}
        with (
            patch.object(
                worker, "require_manager", side_effect=ValueError("unavailable")
            ),
            self.assertRaisesRegex(ValueError, "unavailable"),
        ):
            worker.launch(folder, plan["plan"], state, "systemd")
        self.assertFalse(state["attempts"])
        self.assertFalse((folder / "state.json").exists())

    def test_explicit_source_import_works_in_isolated_worker(self):
        module = self.project / "tools/research_job/calculation.py"
        module.write_text("answer = 42\n")
        (self.project / ENTRY).write_text(
            "from .calculation import answer\n\ndef run(job):\n"
            '    (job.work/"metrics.json").write_text(str(answer))\n'
        )
        self.commit()
        self.change(sources=["tools/research_job/calculation.py"])
        self.fetch(self.command("submit")["run"])
        self.assertEqual((self.destination / "outputs/metrics.json").read_text(), "42")

    def test_bad_checkpoint_never_starts_another_attempt(self):
        result = self.interrupt()
        path = self.store / "sha256" / result["checkpoint"]["object"]["sha256"]
        path.chmod(0o600)
        path.write_bytes(b"40")
        self.command(
            "resume", "--run", result["run"], code=1, message="digest mismatch"
        )
        self.assertEqual(
            len(self.command("status", "--run", result["run"])["attempts"]), 1
        )

    def test_corrupt_output_or_wrong_receipt_is_not_published(self):
        result = self.command("submit")
        run = result["run"]
        self.fetch(
            run,
            "--receipt-sha256",
            "0" * 64,
            code=1,
            message="unexpected result receipt",
        )
        path = self.store / "sha256" / result["outputs"]["metrics.json"]["sha256"]
        path.chmod(0o600)
        path.write_bytes(b"x" * path.stat().st_size)
        self.fetch(run, code=1, message="digest mismatch")
        self.assertFalse(self.destination.exists())

    def test_detect_modified_frozen_source_or_state(self):
        run = self.command("submit")["run"]
        root = self.store / "runs" / run
        state = root / "state.json"
        raw = state.read_bytes()
        state.write_bytes(raw.replace(b"succeeded", b"running"))
        self.command("status", "--run", run, code=1, message="state digest mismatch")
        state.write_bytes(raw)
        path = root / "source" / ENTRY
        path.chmod(0o600)
        path.write_text("print(1)")
        self.command("resume", "--run", run, code=1, message="digest mismatch")

    def test_only_selected_yaml_can_be_uncommitted(self):
        first = self.command("plan")["run"]
        self.change(name="new-trial")
        second = self.command("plan")["run"]
        self.assertNotEqual(first, second)
        self.assertEqual(self.command("submit")["run"], second)
        self.fetch(second)
        self.assertEqual(
            self.config.read_bytes(), (self.destination / "config.yaml").read_bytes()
        )
        extra = self.project / "untracked.txt"
        extra.touch()
        self.command("plan", code=1, message="Only the selected YAML")
        extra.unlink()
        (self.project / "uv.lock").write_text("different")
        self.command("plan", code=1, message="Only the selected YAML")

    def test_duplicate_and_credential_fields_are_rejected(self):
        raw = self.config.read_bytes()
        self.config.write_bytes(raw + b"name: another\n")
        self.command("plan", code=1, message="duplicate YAML key")
        self.config.write_bytes(raw)
        self.change(params={"nested": [{"api_key": "unsafe"}]})
        self.command("plan", code=1, message="credentials")
        self.config.write_bytes(raw + b"broken: [\n")
        self.command("plan", code=1, message="check YAML syntax")
        self.assertFalse(self.store.exists())

    def test_explicit_inputs_and_no_environment_forwarding(self):
        content = b"test data"
        key = hashlib.sha256(content).hexdigest()
        self.change(inputs={"samples": key})
        (self.project / ENTRY).write_text(
            "import os\n\ndef run(job):\n"
            '    assert "TEST_PRIVATE_VARIABLE" not in os.environ\n'
            '    assert os.environ["CUDA_VISIBLE_DEVICES"] == ""\n'
            '    (job.work/"metrics.json").write_bytes(job.inputs["samples"].read_bytes())\n'
        )
        self.commit()
        self.env["TEST_PRIVATE_VARIABLE"] = "private"
        result = self.command("submit", code=2)
        self.assertEqual(result["status"], "failed")
        run = result["run"]
        self.command("resume", "--run", run, code=1, message="no checkpoint")
        (self.store / "sha256").mkdir()
        (self.store / "sha256" / key).write_bytes(content)
        self.command("resume", "--run", run, "--from-start")
        self.fetch(run)
        self.assertEqual(
            (self.destination / "outputs/metrics.json").read_bytes(), content
        )

    def test_refuse_unsafe_or_untracked_paths_and_missing_outputs(self):
        self.change(sources=["tools/../other.py"])
        self.command("plan", code=1, message="list each")
        self.change(sources=[], outputs=["../result"])
        self.command("plan", code=1, message="output filenames")
        self.change(outputs=["absent"])
        status = self.command("submit", code=2)
        self.assertEqual(status["status"], "failed")
        self.assertNotIn("outputs", status)
        self.command("status", "--run", "../../bad", code=1, message="full run ID")

    def test_linked_storage_and_files_are_refused(self):
        link = self.base / "linked"
        link.symlink_to(self.base)
        self.env["RESEARCH_STORE"] = str(link)
        self.command("submit", code=1, message="linked path")
        self.assertFalse((self.base / "runs").exists())
        self.config.unlink()
        self.config.symlink_to(self.project / ENTRY)
        self.command("plan", code=1, message="linked path")

    def test_bootstrap_verifies_transferred_program(self):
        result = self.command("submit")
        code = (self.project / worker.ENGINE).read_bytes()
        query = worker.encode(
            {
                "action": "status",
                "run": result["run"],
                "backend": "local",
                "store": str(self.store),
            }
        )
        cmd = ssh.bootstrap(code, worker.LIMIT)
        self.assertLess(len(cmd.encode()), 4096)
        args = [sys.executable, *shlex.split(cmd)[1:]]
        reply = subprocess.run(
            args, input=code + query, capture_output=True, check=True, timeout=15
        )
        self.assertEqual(json.loads(reply.stdout)["state"]["run"], result["run"])
        bad = subprocess.run(
            args,
            input=b"x" + code[1:] + query,
            capture_output=True,
            check=False,
            timeout=15,
        )
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn(b"Incomplete worker", bad.stderr)


class TransportTests(unittest.TestCase):
    def test_session_is_pinned_ephemeral_and_non_interactive(self):
        pin = base64.b64encode(
            b"\0\0\0\x0bssh-ed25519\0\0\0\x20" + os.urandom(32)
        ).decode()
        env = {
            "SPARK_SERVICE_HOST": "compute.example.ts.net",
            "SPARK_SSH_USER": "researcher",
            "SPARK_SSH_HOSTKEY": "ssh-ed25519 " + pin,
            "DO_NOT_FORWARD": "private",
        }
        with patch.dict(os.environ, env):
            with ssh.session(purpose="job status abc", minutes=3) as (cmd, clean):
                key = Path(cmd[cmd.index("-i") + 1])
                self.assertTrue(key.is_file())
                self.assertIn("StrictHostKeyChecking=yes", cmd)
                self.assertIn("IdentityAgent=none", cmd)
                self.assertIn("ConnectionAttempts=1", cmd)
                self.assertEqual(clean["SPARK_MINUTES"], "3")
                self.assertNotIn("DO_NOT_FORWARD", clean)
                self.assertNotIn("DO_NOT_FORWARD", " ".join(cmd))
            self.assertFalse(key.exists())
            with ssh.session() as (cmd, clean):
                self.assertIn("PubkeyAuthentication=no", cmd)
                self.assertNotIn("SPARK_PURPOSE", clean)
            for field, value in (
                ("SPARK_SERVICE_HOST", "host;date"),
                ("SPARK_SSH_USER", "-o"),
                ("SPARK_SSH_HOSTKEY", "ssh-ed25519 invalid"),
            ):
                with (
                    patch.dict(os.environ, {field: value}),
                    self.assertRaises(ValueError),
                ):
                    ssh.endpoint()

    def test_busy_gpu_fails_before_execution(self):
        with (
            patch.object(
                subprocess, "check_output", return_value="GPU-one, Test, 1, 31, 45"
            ),
            self.assertRaisesRegex(ValueError, "busy"),
        ):
            worker.gpu()
        with (
            patch.object(
                subprocess,
                "check_output",
                side_effect=["GPU-one, Test, 1, 0, 45", "GPU-one"],
            ),
            self.assertRaisesRegex(ValueError, "in use"),
        ):
            worker.gpu()

    def test_service_is_detached_and_requires_linger(self):
        with patch.object(worker, "systemd") as call:
            call.return_value.stdout = "no"
            with self.assertRaisesRegex(ValueError, "lingering"):
                worker.require_manager()
            self.assertEqual(call.call_count, 1)
            call.return_value.stdout = "yes"
            worker.require_manager()
            worker.schedule(Path("run"), ["job"])
            args = call.call_args.args
            self.assertEqual(args[:2], ("systemd-run", "--user"))
            self.assertIn("--collect", args)
            self.assertIn("--property=Type=exec", args)
            self.assertFalse({"--scope", "--wait", "--pipe"} & set(args))
