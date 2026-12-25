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
"${python_bin}" -m py_compile bin/research-init || die "bin/research-init failed to compile" "fix the Python syntax error in bin/research-init"
"${python_bin}" -m compileall -q tests || die "template tests failed to compile" "fix the reported syntax error under tests/"
"${python_bin}" -m unittest discover -s tests || die "template tests failed" "fix the failing test and re-run make test"

tmpdir="$(mktemp -d "${TMPDIR:-/tmp}/research-template-check.XXXXXX")"
cleanup() {
    rm -rf "${tmpdir}"
}
trap cleanup EXIT

./scripts/init_project.sh "${tmpdir}/empty-project" --name "Empty Research Project" --slug empty-research-project --author "Research Team" --description "Empty project initialization check" || die "empty project initialization failed" "run ./scripts/init_project.sh <empty-dir> --name 'Empty Research Project' and inspect the error"
(
    git clone --no-local --quiet "${tmpdir}/empty-project" "${tmpdir}/fresh checkout" || exit 1
    cd "${tmpdir}/fresh checkout" || exit 1
    test -f uv.lock || exit 1
    bash scripts/setup.sh || exit 1
    test -z "$(git status --porcelain)"
) || die "generated empty project checks failed" "cd into a freshly initialized project and run make check"

printf 'OK: template checks, fresh clone setup, clean Git state and recovery tests\n'
