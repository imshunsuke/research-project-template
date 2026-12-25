# Research Project Template

[中文](README.md) | [English](README.en.md)

Reusable [Copier](https://copier.readthedocs.io/) template extracting project-agnostic engineering guardrails from WDM into a clean research repository baseline.

Copier is used so generated projects can later run `uvx copier update --defaults`. First-time initialization does not require Copier flags.

## Prerequisites

- Git
- [uv](https://docs.astral.sh/uv/) (`uvx` is used to run Copier and isolated lint environments)
- Python matching `python_min_version` (default `3.12`; `uv` manages or downloads it automatically)

## Create a New Project

From this repository:

```sh
./scripts/init_project.sh /path/to/my-project --name "My Research Project" --slug my-research-project
```

`./bin/research-init` is the same initializer. If the destination is omitted, the current directory is used.

Optional flags:

- `--author "Team Name"`
- `--description "Short description"`
- `--python-version 3.12`
- `--interactive` (prompt for Copier answers interactively)
- `--force` (overwrite existing template files in a non-empty directory)
- `--no-git-init` (skip `git init`, hook setup, and initial baseline commit)

Re-running the initializer fills missing files and does not overwrite existing files unless `--force` is passed.

You can also invoke Copier directly:

```sh
uvx copier copy /path/to/research-project-template /path/to/my-project
```

## Research directories

Use `research/notes/` to review prior work, `research/reproductions/<project>/` to reproduce others' results, and `research/explorations/<topic>/<study>/` to try out new ideas. Completed explorations can remain in place. Register formal tests of a hypothesis in `experiments/`.

## Update an Existing Project

Generated projects store template provenance in `.copier-answers.yml`. From inside the generated Git repository (with a clean working tree):

```sh
uvx copier update --defaults
```

Copier applies a 3-way merge so local additions and edits (such as `configs/*.yaml` and `research/notes/*.md`) are preserved while template guardrails update.

## Cloud Workspace Bootstrap and CI

Generated projects include rebuildable cloud workspace, bootstrap, and CI definitions without any local paths, credentials, datasets, or model weights:

- `.devcontainer/devcontainer.json`: GitHub Codespaces / Dev Container definition using `mcr.microsoft.com/devcontainers/python:<python_min_version>` (default `3.12`) and the `uv` feature; automatically invokes `bash scripts/setup.sh` via `postCreateCommand` when the container is created
- `scripts/setup.sh`: shared idempotent workspace bootstrap invoked by Codespaces (`postCreateCommand`) and usable manually in any fresh cloud or local checkout; checks or installs `uv`, ensures the target Python version and `.venv` dependencies from `tools/lint/ci-requirements.txt`, configures Git hooks, and runs `make check`
- `scripts/check.sh`: unified local and CI entry for structure, link, literature, note, figure, lint, and test checks
- `.github/workflows/check.yml`: GitHub Actions CI workflow running on `push` and `pull_request` with Python `3.12` (or configured `python_min_version`) and `uv`, executing the same `bash scripts/check.sh` entry used locally
- `.gitlab-ci.yml`: retained for GitLab `merge_request_event` pipelines

The template repository itself also runs `.github/workflows/check.yml` on `push` and `pull_request`. That workflow installs Python `3.12`, confirms Copier is available, and executes `bash scripts/check.sh`.

## What Does Not Go Into Git

The [generated ignore rules](template/.gitignore) match paths and filenames. Store raw inputs in `datasets/raw/`, manifests in `datasets/manifests/` or as `manifest.json` next to the inputs, and run logs in `logs/`. Keep sanitized configurations, experiment results, paper figures and their sources under version control.

Ignore rules only affect untracked files. Review staged changes for secrets embedded in ordinary configuration files.

- `.venv/` and Python caches (`__pycache__/`, `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`)
- `.obsidian/` (local Obsidian workspace state; shared settings live in `obsidian.yaml`)
- `tmp/` at the project root for disposable files. Copier creates it during generation and `scripts/setup.sh` restores it after cloning.
- Credentials, API keys, and `.env` secrets
- Raw datasets, model weights, and experiment tracking outputs (`mlruns/`, `mlartifacts/`)
- OS metadata (`.DS_Store`)

## Checks Included in Generated Projects

Run inside a generated project:

```sh
make lint
make test
make check
bash scripts/check.sh
```

Or run individual checks:

- `python3 tools/lint/check_directories.py` — directory allowlist (`tools/lint/allowed-directories.txt`)
- `python3 tools/lint/check_links.py` — Markdown internal links plus image and attachment links
- `python3 tools/lint/check_note_tree.py` — numbered note hierarchy, local Markdown links, literature index ordering, and no bibliography headings inside notes
- `python3 tools/lint/check_visual_sources.py` — rendered figures/tables/PDFs paired with editable `.tex` sources and booktabs/caption checks (excluding `research/literature/*.pdf`)
- `python3 tools/lint/check_graph.py --repository` — `obsidian.yaml` schema, pinned `revision`, `tools/lint/graph-nodes.txt` integrity, and `.obsidian/` Git isolation
- `python3 tools/lint/check_architecture.py` — Python package layer boundaries (`utils` -> `src/<pkg>` -> `tools` -> `scripts`/`tests`), no `sys.path`/`PYTHONPATH` hacks, no import cycles
- `uv run --no-project --python 3.12 --with-requirements tools/lint/comment-requirements.txt python tools/lint/check_comments.py` — prohibits code comments (except shebangs and PEP 723 script metadata)
- `python3 tools/lint/check_markdown_approval.py` — requires explicit approval for newly added Markdown paths

If a check is run outside a Git repository, it stops with:

```
当前目录不是 Git 仓库
需要先运行 git init，或者从模板初始化项目
当前检查因此没有继续执行
```

## Template Repository Checks

Run in this template repository:

```sh
make check
```

This lints the template, runs template tests, initializes an empty project in a temporary directory, and runs the generated project's `scripts/check.sh`.

## What Was Excluded (Project-Specific Rules)

The following WDM-specific rules are intentionally **not** part of this template and should be added per project only if needed:

- Benchmark trajectory layouts, `task-metadata.json`, and `BenchRun` rollout harnesses (`check_benchmark.py`)
- Decision-point dataset and question YAML schemas (`check_dataset.py`)
- Model registries, `model.yaml`, and Git LFS pointer/filter rules (`check_models.py`, `check_lfs_changes.py`, `.lfsconfig`)
- Experiment config matrices and table vocabulary checks (`check_experiment_configs.py`, `check_table_vocab.py`)
- Internal skill-copy mirroring (`check_skill_copies.py`) and WDM-specific `d4c-portrait-graph` settings
