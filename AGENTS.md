# Research Project Template Guidelines

This repository is the Copier template used to create research projects. GitHub is the source of truth.

Codex changes to this template go through a pull request from a dedicated branch based on the latest `origin/main`. Keep concurrent work by other contributors out of the branch and leave merging to the reviewer.

The default README is Chinese in `README.md`. The English version is `README.en.md`. Generated projects use the same pair.

## Initialize a project

```sh
./scripts/init_project.sh /path/to/my-project --name "My Research Project"
```

`./bin/research-init` is the same initializer. Re-running it fills missing files and does not overwrite existing files unless `--force` is passed.

## Local checks

```sh
make check
bash scripts/check.sh
```

These commands lint the template, run template tests, initialize an empty project in a temporary directory, and run the generated project's `scripts/check.sh`.

## Generated project layout

Generated projects keep research records out of the repository root:

- `docs/`: documentation
- `research/notes/`: summaries and comparisons of prior work
- `research/literature/`: literature index
- `research/reproductions/<project>/`: attempts to reproduce others' results
- `research/explorations/<topic>/<study>/`: small trials of new ideas
- `figures/`, `publications/`, `experiments/`: figures, papers, and formal experiment records
- `tmp/`: disposable files ignored by Git in generated projects
- `scripts/`, `tests/`, `tools/lint/`: automation and checks
- `obsidian.yaml` plus local gitignored `.obsidian/`: Obsidian configuration
