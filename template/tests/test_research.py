from itertools import combinations
from pathlib import Path
import os
import sys
import subprocess
import tempfile
import unittest

import yaml

from tools.lint.check_research import REQUIREMENTS, TRAINING, parse


class ContributionTests(unittest.TestCase):
    def test_every_combination_with_and_without_training(self):
        self.assertEqual(set(REQUIREMENTS), {"benchmark", "method", "model", "system", "empirical"})
        for count in range(6):
            for kinds in combinations(REQUIREMENTS, count):
                for training in (True, False):
                    config = {"contributions": list(kinds), "training": training}
                    required, _ = parse(yaml.safe_dump(config))
                    expected = set(TRAINING if training else ())
                    for kind in kinds:
                        expected.update(REQUIREMENTS[kind])
                    self.assertEqual(required, sorted(expected))

    def test_invalid_selection_cannot_silently_disable_checks(self):
        for text in (
            "", "{}", "contributions: empirical", "contributions: [unknown]",
            "contributions: [model, model]", "contributions: [system]\ncontributions: []",
            "contributions: []\ntraining: 'false'", "contributions: []\nevidnce: {}",
            "contributions: []\nevidence: {typo: {}}",
            "contributions: []\nevidence: {recipe: {}, recipe: {}}",
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse(text)

    def test_cli_and_change_of_direction(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            project = Path(__file__).resolve().parents[1]
            config = root / "research.yaml"
            report = root / "results.txt"
            report.write_text("Evaluation results", encoding="utf-8")
            data = {"contributions": ["method", "benchmark"], "evidence": {}}

            def run(success, *, plan=False):
                config.write_text(yaml.safe_dump(data), encoding="utf-8")
                result = subprocess.run(
                    [sys.executable, "-m", "tools.lint.check_research", *(["--plan"] if plan else [])],
                    capture_output=True, text=True, cwd=root, env=dict(os.environ, PYTHONPATH=str(project)),
                )
                self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
                return result.stdout

            plan = run(True, plan=True)
            self.assertEqual(plan.count("evidence.baselines:"), 1)
            self.assertIn("evidence.leakage:", plan)
            self.assertIn("evidence.ablations:", run(False))
            record = {"path": report.name, "finding": "No overlap in the audited split."}
            data["evidence"] = {key: dict(record) for key in parse(yaml.safe_dump(data))[0]}
            self.assertIn("Git-tracked", run(False))
            subprocess.run(["git", "add", report.name], cwd=root, check=True)
            run(True)
            data["contributions"] = ["method"]
            data["evidence"]["leakage"]["path"] = "retired.txt"
            run(True)
            data["evidence"]["baselines"]["finding"] = " "
            self.assertIn("nonempty finding", run(False))
            data["evidence"]["baselines"]["finding"] = "Matched baselines"
            report.write_bytes(b"")
            self.assertIn("empty file", run(False))
            report.unlink()
            report.symlink_to(config)
            self.assertIn("symlink", run(False))
            data["contributions"] = ["empirical"]
            self.assertIn("evidence.robustness:", run(False))
