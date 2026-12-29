"""Check the evidence index for the selected paper contributions."""
import argparse
from pathlib import Path
import sys

import yaml

from tools.lint.git_paths import paths


REQUIREMENTS = {
    "benchmark": ("annotation_quality", "data_split", "leakage", "baselines"),
    "method": ("baselines", "matched_budget", "ablations", "applicability"),
    "model": ("training_data", "recipe", "compute_cost", "capabilities", "model_revision"),
    "system": ("end_to_end", "reliability", "latency", "cost_per_task"),
    "empirical": ("question", "controls", "robustness", "failure_cases", "limitations"),
}
TRAINING = ("training_data", "recipe", "compute_cost")
KNOWN = set().union(*REQUIREMENTS.values(), TRAINING)


class ResearchLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        mapping = super().construct_mapping(node, deep)
        if len(mapping) != len(node.value) or not all(isinstance(key, str) for key in mapping):
            raise ValueError("use unique string keys in each mapping")
        return mapping


def parse(text):
    config = yaml.load(text, Loader=ResearchLoader)
    if not isinstance(config, dict) or config.keys() - {"contributions", "training", "evidence"}:
        raise ValueError("expected a mapping with contributions, optional training and evidence")
    kinds = config.get("contributions")
    if not isinstance(kinds, list) or not all(isinstance(k, str) and k in REQUIREMENTS for k in kinds):
        raise ValueError(f"contributions must be a list drawn from {', '.join(REQUIREMENTS)} or []")
    if len(set(kinds)) != len(kinds):
        raise ValueError("remove duplicate contributions")
    training = config.get("training", False)
    if not isinstance(training, bool):
        raise ValueError("training must be true or false")
    evidence = config.get("evidence", {})
    if not isinstance(evidence, dict):
        raise ValueError("evidence must map criterion names to path and finding")
    unknown = evidence.keys() - KNOWN
    if unknown:
        raise ValueError(f"unknown evidence: {', '.join(sorted(unknown))}")
    required = {key for kind in kinds for key in REQUIREMENTS[kind]}
    if training:
        required.update(TRAINING)
    return sorted(required), evidence


def problem(root, tracked, record):
    if not isinstance(record, dict) or record.keys() != {"path", "finding"}:
        return "provide path and finding"
    name, finding = record["path"], record["finding"]
    if not isinstance(finding, str) or not finding.strip():
        return "write a nonempty finding"
    if not isinstance(name, str) or name == "research.yaml" or name not in tracked:
        return "reference a Git-tracked evidence file by its exact repository-relative path"
    path = root / name
    if any(part.is_symlink() for part in [path, *path.parents] if part.is_relative_to(root)):
        return "use a regular file, not a symlink"
    if not path.is_file() or not path.stat().st_size:
        return f"missing or empty file {name!r}"
    return None


def check(root, plan=False):
    config = root / "research.yaml"
    if config.is_symlink():
        raise ValueError("research.yaml must be a regular file")
    required, evidence = parse(config.read_text(encoding="utf-8"))
    if not required:
        print("No contribution selected. Set contributions in research.yaml when ready.")
        return
    tracked = paths("ls-files", "--cached", "-z", cwd=root)
    missing = []
    for key in required:
        issue = problem(root, tracked, evidence.get(key))
        print(f"evidence.{key}: {issue or 'OK'}")
        if issue:
            missing.append(key)
    if missing and not plan:
        raise ValueError(f"{len(missing)} unmet criteria. Update evidence in research.yaml.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", action="store_true", help="show gaps without requiring complete evidence")
    args = parser.parse_args()
    try:
        check(Path.cwd(), args.plan)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        sys.exit(f"research.yaml: {exc}")


if __name__ == "__main__":
    main()
