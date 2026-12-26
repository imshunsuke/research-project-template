"""Exercise recovery with disposable checkouts and no network or credentials."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools import artifacts


ROOT = Path(__file__).resolve().parents[1]
CONFIG = "configs/trial.json"
DATA = "datasets/raw/sample.txt"
OUTPUT = "tmp/runs/result.txt"
CHECKPOINT = "tmp/runs/progress.json"
MANIFEST = "experiments/manifests/trial.json"


class CloudContract(unittest.TestCase):
    def test_setup_entries_and_handoff(self):
        for provider in (".cursor", ".agents"):
            config = json.loads((ROOT / provider / "environment.json").read_bytes())
            self.assertEqual(config, {"install": "bash scripts/setup.sh"})
        command = json.loads((ROOT / ".devcontainer/devcontainer.json").read_bytes())["postCreateCommand"]
        self.assertEqual(command, "bash scripts/setup.sh")
        with patch("builtins.print"):
            artifacts.status()
        for path in (ROOT / "experiments/manifests").glob("*.json"):
            artifacts.read_run(path.stem)

    def test_object_store_uses_explicit_key_and_no_shell(self):
        with patch("subprocess.run") as run:
            for upload in (False, True):
                artifacts.copy_object("s3://bucket/project", "sha256/abc", Path("a file"), upload=upload)
                args = ["s3://bucket/project/sha256/abc", "a file"]
                run.assert_called_with(["aws", "s3", "cp", *(args[::-1] if upload else args),
                                        "--only-show-errors"], check=True)


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.base = Path(area.name).resolve()
        self.store = self.base / "objects"
        self.store.mkdir()
        self.work = self.base / "first"
        self.work.mkdir()
        self.env = {"HOME": str(self.work), "PATH": os.environ["PATH"], "GIT_CONFIG_NOSYSTEM": "1",
                    "RESEARCH_STORE": str(self.store), "PYTHONDONTWRITEBYTECODE": "1"}
        self.git("init", "-q")
        for name in ("tools/artifacts.py", "tools/__init__.py", ".gitignore"):
            self.write(name, (ROOT / name).read_bytes())
        self.write("docs/handoff.json", b'{"goal":"G","verified":"V","next":"N","run":null}')
        self.write(CONFIG, b'{"factor": 2}')
        self.write("uv.lock", b"version = 1")
        self.commit()
        self.write(DATA, b"1 2 3")
        self.write(CHECKPOINT, b'{"processed": 2, "sum": 3}')
        self.write(OUTPUT, str(self.calculate()).encode())

    def write(self, path, data):
        dest = self.work / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)

    def calculate(self):
        config = json.loads((self.work / CONFIG).read_bytes())
        return sum(map(int, (self.work / DATA).read_bytes().split())) * config["factor"]

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
            cwd=self.work, env=self.env, text=True,
        ).strip()

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "Save research state")

    def cli(self, *args, error=None):
        proc = subprocess.run([sys.executable, "-B", "-m", "tools.artifacts", *args],
                              cwd=self.work, env=self.env, capture_output=True, text=True)
        if error:
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn(error, proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)
        else:
            self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def save(self, **kwargs):
        self.cli("save", "trial", "--config", CONFIG, "--input", DATA,
                 "--output", OUTPUT, "--checkpoint", CHECKPOINT, **kwargs)

    def replace_machine(self):
        commit = self.git("rev-parse", "HEAD")
        self.save()
        record = json.loads((self.work / MANIFEST).read_bytes())
        self.assertEqual(record["commit"], commit)
        self.assertNotIn(str(self.base), json.dumps(record))
        self.write("docs/handoff.json", json.dumps({
            "goal": "Sum the sample", "verified": "First two rows", "next": "Resume at row 3", "run": "trial"
        }).encode())
        self.commit()
        remote = self.base / "remote.git"
        self.git("clone", "-q", "--bare", "--no-local", ".", str(remote))
        shutil.rmtree(self.work)
        self.work = self.base
        self.env["HOME"] = str(self.base)
        self.git("clone", "-q", "--no-local", str(remote), "new checkout")
        self.work = self.base / "new checkout"
        for name in (DATA, OUTPUT, CHECKPOINT):
            self.assertFalse((self.work / name).exists())
        return record

    def test_cold_restore_and_resume(self):
        self.replace_machine()
        self.assertIn("Resume at row 3", self.cli("status"))
        self.cli("verify", "trial")
        self.assertFalse((self.work / DATA).exists())
        self.cli("resume")
        self.cli("restore", "trial")
        progress = json.loads((self.work / CHECKPOINT).read_bytes())
        remaining = (self.work / DATA).read_bytes().split()[progress["processed"]:]
        resumed = (progress["sum"] + sum(map(int, remaining))) * 2
        self.assertEqual(resumed, 12)
        self.assertEqual(self.calculate(), int((self.work / OUTPUT).read_bytes()))
        self.assertEqual(self.calculate(), resumed)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_missing_or_corrupt_last_object_does_not_publish_partial_data(self):
        record = self.replace_machine()
        obj = self.store / "sha256" / record["files"][-1]["sha256"]
        obj.write_bytes(b"corrupt")
        self.cli("restore", "trial", error="SHA-256 mismatch")
        obj.unlink()
        self.cli("restore", "trial", error="missing object")
        self.assertFalse((self.work / DATA).exists())

    def test_config_and_lock_drift_are_detected(self):
        self.replace_machine()
        for name in (CONFIG, "uv.lock"):
            original = (self.work / name).read_bytes()
            self.write(name, b"changed")
            self.cli("verify", "trial", error="differs from run")
            self.cli("resume", error="differs from run")
            self.assertFalse((self.work / DATA).exists())
            self.write(name, original)

    def test_verify_and_restore_reject_linked_lock_even_if_bytes_match(self):
        self.replace_machine()
        lock = self.work / "uv.lock"
        external = self.base / "elsewhere.lock"
        lock.rename(external)
        lock.symlink_to(external)
        for mode in ("verify", "restore"):
            self.cli(mode, "trial", error="differs from run")
        self.assertFalse((self.work / DATA).exists())

    def test_invalid_handoff_stops_before_recovery(self):
        self.cli("resume", error="set run")
        self.write("docs/handoff.json", b'{"goal":"G","verified":"V","next":"N","run":"../outside"}')
        self.cli("status", error="run name")

    def test_conflicting_local_work_is_preserved(self):
        self.replace_machine()
        self.write(OUTPUT, b"do not replace")
        self.cli("restore", "trial", error="refusing to replace")
        self.assertEqual((self.work / OUTPUT).read_bytes(), b"do not replace")
        self.assertFalse((self.work / DATA).exists())

    def test_unsafe_paths_and_local_store_are_rejected(self):
        for path in ("../file", ".env", "datasets/raw/../../.env", "datasets/raw/.env", "/tmp/raw"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                artifacts.local(path, "datasets/raw/")
        (self.work / DATA).unlink()
        (self.work / DATA).symlink_to(self.work / CONFIG)
        self.save(error="symbolic")
        (self.work / DATA).unlink()
        self.write(DATA, b"safe")
        self.env["RESEARCH_STORE"] = str(self.work)
        self.save(error="outside")
        self.assertFalse((self.work / MANIFEST).exists())

    def test_dirty_code_and_reused_names_fail(self):
        self.write(CONFIG, b"changed")
        self.save(error="commit the exact code")
        self.commit()
        self.save()
        self.save(error="run already exists")
