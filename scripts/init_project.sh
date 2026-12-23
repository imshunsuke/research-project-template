#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "${script_dir}/.." && pwd)"

if [ "$#" -eq 0 ]; then
    exec python3 "${repo_root}/bin/research-init" .
fi

exec python3 "${repo_root}/bin/research-init" "$@"
