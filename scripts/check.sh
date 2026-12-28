#!/usr/bin/env bash
set -euo pipefail

die() {
    printf 'Error: %s\n' "$1" >&2
    printf 'Fix: %s\n' "$2" >&2
    exit 1
}

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "${script_dir}/.." && pwd)"
cd "${repo_root}"

python_bin="${PYTHON:-python3}"

bash -n scripts/init_project.sh || die "scripts/init_project.sh has invalid shell syntax" "fix the reported shell syntax and re-run bash -n scripts/init_project.sh"
bash -n scripts/check.sh || die "scripts/check.sh has invalid shell syntax" "fix the reported shell syntax and re-run bash -n scripts/check.sh"
"${python_bin}" -m py_compile bin/research-init bin/research-update || die "template commands failed to compile" "fix the Python syntax error under bin/"
"${python_bin}" -m compileall -q tests || die "template tests failed to compile" "fix the reported syntax error under tests/"
"${python_bin}" -m unittest discover -s tests || die "template tests failed" "fix the failing test and re-run make test"

tmpdir="$(mktemp -d "${TMPDIR:-/tmp}/research-template-check.XXXXXX")"
cleanup() {
    rm -rf "${tmpdir}"
}
trap cleanup EXIT

./scripts/init_project.sh "${tmpdir}/empty-project" --name "Empty Research Project" --slug empty-research-project --author "Research Team" --description "Empty project initialization check" || die "empty project initialization failed" "run ./scripts/init_project.sh <empty-dir> --name 'Empty Research Project' and inspect the error"
export RESEARCH_STORE="${tmpdir}/objects"
mkdir -p "$RESEARCH_STORE"
(
    cd "${tmpdir}/empty-project"
    git config user.name "Template Test"
    git config user.email "template@example.invalid"
    printf 'scale: 3\n' > configs/trial.yaml
    git add configs/trial.yaml
    git commit -qm "Record trial configuration"
    mkdir -p datasets/raw tmp/runs
    printf '1 2 3 4\n' > datasets/raw/sample
    printf '3\n' > tmp/runs/partial
    printf '30\n' > tmp/runs/result
    uv run --locked python -m tools.artifacts save trial --config configs/trial.yaml \
        --input datasets/raw/sample --checkpoint tmp/runs/partial --output tmp/runs/result
    printf '%s\n' '{"goal":"Sum four values","verified":"First two processed","next":"Resume at row three","run":"trial"}' > docs/handoff.json
    git add docs/handoff.json experiments/manifests/trial.json
    git commit -qm "Hand off a saved run"
)
(
    git clone --no-local --quiet "${tmpdir}/empty-project" "${tmpdir}/fresh checkout" || exit 1
    cd "${tmpdir}/fresh checkout" || exit 1
    test -f uv.lock || exit 1
    test ! -e tmp/runs/partial || exit 1
    bash scripts/setup.sh || exit 1
    make status | grep -F 'Resume at row three' || exit 1
    make resume || exit 1
    .venv/bin/python - <<'PY' || exit 1
from pathlib import Path
import yaml

values = list(map(int, Path("datasets/raw/sample").read_text().split()))
scale = yaml.safe_load(Path("configs/trial.yaml").read_bytes())["scale"]
resumed = int(Path("tmp/runs/partial").read_text()) + sum(values[2:])
if not resumed * scale == sum(values) * scale == int(Path("tmp/runs/result").read_text()) == 30:
    raise SystemExit("Recovered checkpoint and full run must both produce 30")
PY
    test -z "$(git status --porcelain)"
) || die "generated empty project checks failed" "cd into a freshly initialized project and run make check"

"${tmpdir}/fresh checkout/.venv/bin/python" -B tests/check_job_cycle.py "$tmpdir" || die "research job handoff failed" "verify the generated job targets and the worker state"
printf 'OK: template checks, fresh clone setup, clean Git state and recovery tests\n'
