import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class GeneratedGitignoreTests(unittest.TestCase):
    def test_default_staging_separates_local_files_from_research_records(self):
        ignored = {
            "research/literature/paper.pdf", "research/literature/notes.md",
            ".env", ".env.local", "configs/.env.production", "credentials.json",
            "configs/secrets.yaml", "secrets/manifest.json", "keys/api.key",
            "private.pem", "cert.p12", "id_ed25519", "auth/service-account.json",
            "configs/wandb/token.txt", "configs/dev.secrets.json", "configs/logs/.env",
            "src/logs/.env", "src/logs/secrets/private.json",
            "models/weights.safetensors", "models/model-00001-of-00002.bin",
            "models/adapter_model.bin", "checkpoints/step-42.ckpt", "nested/weights/fold.bin",
            "checkpoints/optimizer.pt", "model.pth", "model.gguf", "net.onnx",
            "datasets/raw/train.csv", "datasets/raw/sample.jsonl", "datasets/raw/split/data.parquet",
            "datasets/raw/images/01.png", "datasets/source-a/raw/sample.zip", "data/raw/data.json",
            "datasets/raw/manifest.key", "datasets/raw/secrets/manifest.json",
            "experiments/run.log", "experiments/train.log.1", "logs/train.jsonl",
            "experiments/logs/debug.txt", "run/events.out.tfevents.123", "wandb/run/trace.json",
            "mlruns/run/metrics", "mlartifacts/model/data", ".obsidian/workspace.json",
        }
        kept = {
            "research/notes/reading.md", "benchmarks/manifest.json", "models/model.yaml",
            "examples/quickstart.py",
            ".env.example", "configs/.env.template", "configs/runs/train.yaml",
            "configs/logs/console.yaml", "configs/wandb/tracking.yml", "configs/credentials.example.json",
            "models/config.json", "models/model.safetensors.index.json", "checkpoints/manifest.json",
            "datasets/manifests/train.jsonl", "datasets/raw/manifest.json", "datasets/raw/source.json",
            "datasets/raw/split/manifest.yaml", "datasets/raw/SHA256SUMS", "datasets/raw/README.md",
            "datasets/raw/shard.parquet.sha256", "data/raw/manifest.csv",
            "experiments/results/metrics.json", "experiments/runs/scores.csv", "results/test.parquet",
            "research/explorations/demo/results/predictions.jsonl", "fixtures/example.bin",
            "publications/figures/curve.tex", "publications/figures/curve.png", "publications/papers/main.pdf",
            "publications/papers/tables/result.tex", "publications/papers/figures/overview.pdf",
        }
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "project"
            init = subprocess.run(
                [str(ROOT / "scripts/init_project.sh"), str(project), "--name", "Logs"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(init.returncode, 0, msg=init.stdout + init.stderr)
            git = ["git", "-c", f"core.excludesFile={os.devnull}"]
            tracked = subprocess.check_output([*git, "ls-files", "--", "src"], cwd=project, text=True)
            self.assertIn("src/logs/__init__.py", tracked.splitlines())
            for name in ignored | kept:
                path = project / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.touch()
            subprocess.run([*git, "add", "-A"], cwd=project, check=True)
            staged = subprocess.check_output(
                [*git, "diff", "--cached", "--name-only", "-z"], cwd=project, text=True,
            )
            self.assertSetEqual(set(staged.split("\0")) - {""}, kept)
