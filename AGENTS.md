# Research Project Template Guidelines

This repository is the Copier template used to create research projects. GitHub is the source of truth.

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
- `research/notes/`: working notes
- `research/literature/`: literature index
- `figures/`, `publications/`, `experiments/`: figures, papers, and experiment records
- `scripts/`, `tests/`, `tools/lint/`: automation and checks
- `obsidian.yaml` plus local gitignored `.obsidian/`: Obsidian configuration
