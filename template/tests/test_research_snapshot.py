import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = "tools/research_snapshot.py"
PROJECT = Path(__file__).resolve().parents[1]
CONFIG = "configs/trial.yaml"
DATA = "datasets/manifests/split.json"
RESULT = "experiments/results/可复核 result.json"
RECORD = (
    "record",
    "snapshot.json",
    "--config",
    CONFIG,
    "--output",
    RESULT,
    "--input",
    DATA,
)


class ResearchSnapshotTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "project"
        (self.root / "tools").mkdir(parents=True)
        shutil.copyfile(PROJECT / TOOL, self.root / TOOL)
        self.git("init", "-q")
        self.write(
            ".copier-answers.yml",
            "_commit: abcdef1\n_src_path: https://example.org/private\n",
        )
        self.write(CONFIG, "seed: 1\n")
        self.write(DATA, "[2, 3]\n")
        self.write(RESULT, "5\n")
        self.commit()

    def git(self, *args):
        return subprocess.check_output(
            [
                "git",
                "-c",
                "user.name=Research",
                "-c",
                "user.email=research@example.invalid",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            cwd=self.root,
            text=True,
        ).strip()

    def run_tool(self, *args, error=None):
        process = subprocess.run(
            [sys.executable, "-B", TOOL, *args],
            cwd=self.root,
            text=True,
            check=False,
            capture_output=True,
        )
        if error:
            self.assertNotEqual(process.returncode, 0)
            self.assertNotIn("Traceback", process.stderr)
            self.assertIn(error, process.stderr)
        else:
            self.assertEqual(process.returncode, 0, process.stderr)
        return process.stdout

    def write(self, name, text):
        dest = self.root / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")

    def commit(self):
        self.git("add", "--all")
        self.git("commit", "-qm", "Save reviewed files")

    def test_recover_exact_files_after_upgrade_in_an_independent_clone(self):
        self.write("uv.lock", "lock v1\n")
        self.commit()
        head = self.git("rev-parse", "HEAD")
        self.run_tool(*RECORD)
        raw = (self.root / "snapshot.json").read_text(encoding="utf-8")
        self.assertNotIn("example.org", raw)
        self.assertNotIn(str(self.root), raw)
        record = json.loads(raw)
        self.assertEqual((record["commit"], record["template"]), (head, "abcdef1"))
        self.assertEqual(
            {f["path"]: f["sha256"] for f in record["files"]},
            {
                path: hashlib.sha256((self.root / path).read_bytes()).hexdigest()
                for path in (CONFIG, DATA, RESULT, "uv.lock")
            },
        )
        self.run_tool("verify", "snapshot.json", "--checkout")
        self.write(RESULT, "6\n")
        self.write("uv.lock", "new lock\n")
        self.write(".copier-answers.yml", "_commit: 234567a\n")
        self.commit()
        new = self.root.parent / "new clone"
        self.git("clone", "-q", "--no-local", ".", str(new))
        self.root = new
        self.run_tool("verify", "snapshot.json")
        self.run_tool("verify", "snapshot.json", "--checkout", error="checkout differs")
        fresh = new.parent / "recovered"
        self.run_tool("restore", "snapshot.json", str(fresh))
        self.assertEqual((fresh / RESULT).read_text(), "5\n")
        self.assertEqual((fresh / "uv.lock").read_text(), "lock v1\n")
        self.assertFalse((fresh / TOOL).exists())
        self.assertEqual((new / RESULT).read_text(), "6\n")
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_reused_destinations_dirty_and_missing_files_fail(self):
        self.run_tool(*RECORD)
        self.run_tool(*RECORD, error="File exists")
        self.run_tool("restore", "snapshot.json", "experiments", error="new directory")
        self.write(RESULT, "local edits")
        self.run_tool(*RECORD, error="checkout differs")
        self.assertEqual((self.root / RESULT).read_text(), "local edits")
        self.write(RESULT, "5\n")
        self.run_tool(*RECORD, "--output", RESULT, error="duplicate")
        self.run_tool(
            *RECORD, "--input", "models/absent.json", error="missing committed"
        )
        self.run_tool(
            *RECORD, "--input", "datasets/manifests/../../a", error="relative path"
        )

    def test_no_partial_output_for_a_tampered_manifest(self):
        self.run_tool(*RECORD)
        original = json.loads((self.root / "snapshot.json").read_bytes())
        self.assertEqual(len(original["files"]), 3)
        for field, value in (
            ("template", "tampered"),
            ("version", True),
            ("commit", "HEAD"),
            ("files", original["files"] + [original["files"][0]]),
            ("files", [{"role": "output", "path": "experiments/../../outside"}]),
            (
                "files",
                [*original["files"][:-1], {**original["files"][-1], "bytes": 999}],
            ),
        ):
            with self.subTest(field=field):
                self.write("bad.json", json.dumps({**original, field: value}))
                self.run_tool("restore", "bad.json", "staged", error="Snapshot failed")
                self.assertFalse((self.root / "staged").exists())

    def test_links_lfs_and_absent_history_never_count_as_originals(self):
        link = self.root / "experiments/linked"
        os.symlink(self.root / RESULT, link)
        self.write(
            "experiments/weights",
            "version https://git-lfs.github.com/spec/v1\noid sha256:"
            + "a" * 64
            + "\nsize 128\n",
        )
        self.commit()
        self.run_tool(
            *RECORD, "--output", "experiments/linked", error="regular Git file"
        )
        self.run_tool(
            *RECORD, "--output", "experiments/weights", error="Git LFS pointer"
        )
        self.run_tool(*RECORD)
        self.commit()
        shallow = self.root.parent / "shallow"
        self.git("clone", "-q", "--no-local", "--depth=1", ".", str(shallow))
        self.root = shallow
        self.run_tool("verify", "snapshot.json", error="Snapshot failed")
