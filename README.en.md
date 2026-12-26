# Research Project Template

[中文](README.md) · [Quick start](#quick-start) · [Template guide](docs/README.md#english) · [Generated project guide](template/docs/README.md#english)

Use [Copier](https://copier.readthedocs.io/) to create a Python research repository where researchers and AI agents can trace a paper figure back to an experiment, pick up work on another machine and export selected files for publication.

## From research question to paper

Imagine comparing two learning rates. A few weeks later, a collaborator asks which data produced the curves in your paper, how to reproduce them and which files can be shared.

```mermaid
flowchart LR
    A["Literature and hypothesis"] --> B["Data and evaluation"]
    B --> C["Experiment"]
    C --> D["Paper and figures"]
    D --> E["Public snapshot"]
    C --> F["Save data and checkpoints"]
    F -->|Restore on another machine| C
```

| Question | Where to look in the generated project |
| --- | --- |
| Did only the learning rate change? | Compare the two files in `configs/`, use the same protocol from `benchmarks/` and record metrics and rerun commands in `experiments/`. |
| Where should the next person start? | Record progress in `docs/handoff.json`. Run `make status` to see the next step and `make resume` to verify and restore saved files from external storage. |
| Which run produced the curve? | Link the paper notes to the experiment record. Keep each figure and its matching LaTeX source in `publications/figures/`. Run `make check` to check links, figure sources and code. |
| How do we share the code and figures? | Select individual files in `tools/release-files.txt`, test the snapshot and export it to a separate directory. Internal notes and Git history stay in the original repository by default. |

[See how to organize the learning rate comparison](docs/README.md#example-comparing-learning-rates)

## Quick start

Install Git, Bash, Make, Python 3 and [uv](https://docs.astral.sh/uv/). The following commands create `lr-study/` next to the template checkout.

```sh
git clone https://github.com/imshunsuke/research-project-template.git
cd research-project-template
./scripts/init_project.sh ../lr-study --name "Learning Rate Study" --slug lr-study
cd ../lr-study
make check
make status
```

The initializer creates a separate Git repository, commits `uv.lock` and configures Git hooks. The first `make status` prompts you to record a hypothesis. If you use Obsidian, open `lr-study/` as a vault and start at `1 Learning Rate Study.md` for the dataset, experiment and paper indexes.

## Where do my files go?

The commands above create two folders side by side. `research-project-template/` holds the template. Your research goes in `lr-study/`. Here are the files and folders you’ll use most often.

```text
lr-study/
├── 1 Learning Rate Study.md   Start here for the research indexes
├── research/
│   ├── literature/            List references
│   ├── notes/                 Write reading notes
│   └── explorations/          Record ideas and early trials
├── datasets/                  Document sources, licenses and splits
├── benchmarks/                Define evaluation methods and metrics
├── configs/                   Save parameters for each run
├── src/lr_study/              Write reusable Python code
├── scripts/                   Add scripts to run experiments
├── experiments/               Record comparisons, results and rerun commands
├── publications/
│   ├── papers/                Write papers
│   └── figures/               Keep figures with their LaTeX sources
└── docs/handoff.json          Record verified findings and the next step
```

## Further reading

- **Project setup and maintenance** · [Initialization options](docs/README.md#initialization-options) · [Update a project](docs/README.md#update-a-project) · [Maintain the template](docs/README.md#maintenance)
- **Research workflow** · [Research layout](template/docs/README.md#research-layout) · [Cloud recovery](template/docs/README.md#cloud-recovery) · [Checks](template/docs/README.md#checks) · [Public export](template/docs/README.md#public-export)
