# Template documentation

This repository generates research projects with a shared directory layout, Obsidian settings, link checks, initialization, and GitHub Actions.

## Initialize

```sh
./scripts/init_project.sh /path/to/my-project --name "My Research Project"
```

Copier is used so later projects can run `uvx copier update --defaults`. Users do not need to learn Copier flags for the first initialization.

## Check

```sh
make check
```

The template check initializes an empty project in a temporary directory and runs the generated project's unified check entry.
