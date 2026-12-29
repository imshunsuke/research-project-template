# Research Project Template

[中文](README.md) · [Quick start](#quick-start) · [Research example](#comparing-learning-rates) · [Template guide](docs/README.md#english) · [Generated project guide](template/docs/README.md#english)

Use [Copier](https://copier.readthedocs.io/) to create a Python research repository where researchers and AI agents can trace a paper figure back to an experiment, pick up work on another machine and export selected files for publication.

## From research question to paper

Could a collaborator reproduce a curve in your paper six months later? Keep the data split, evaluation method and run commands together, and link your paper notes to the experiment that produced the curve.

[Paper contributions and evidence](template/docs/README.md#paper-contributions-and-evidence) maps benchmark, method, model, system and empirical papers to questions and deliverables. You can start with an observation and decide what to claim later.

Combine contributions in the generated [research.yaml](template/docs/README.md#configure-research-checks), preview evidence with `make research-plan` and validate it with `make check`.

```mermaid
flowchart LR
    A["Literature and hypothesis"] --> B["Data and evaluation"]
    B --> C["Experiment"]
    C --> D["Paper and figures"]
    D --> E["Public snapshot"]
    C --> F["Save data and checkpoints"]
    F -->|Restore on another machine| C
```

Run `make check` to check code, note links and figure sources. On a new machine, `make resume` verifies and restores saved files from external storage. For publication, export selected files to a separate directory. Internal notes and Git history stay in the original repository by default.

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

## Comparing learning rates

**Does reducing the learning rate from `0.001` to `0.0003` improve validation accuracy?** Here is how to organize that study in `lr-study/`. You supply the training data and script.

1. **State the hypothesis.** Record the question, baseline and metric in `experiments/1.2 Experiments.md`. Write the goal and next step in `docs/handoff.json` and run `make status` to preview the handoff.
2. **Control the comparison.** Document the data split in `datasets/` and the accuracy calculation in `benchmarks/`. Create `configs/baseline.yaml` and `configs/lower-lr.yaml`. Keep the model, split, seed and epoch count fixed and vary only the learning rate.
3. **Run both configurations.** Put training logic in `src/lr_study/` and the entry point in `scripts/train.py`. Commit the code and configurations before running them. Record the Git commit, configuration, command and measured accuracy for each run in the experiment index.
4. **Hand off a run.** Follow [cloud recovery](template/docs/README.md#cloud-recovery) to save a separate manifest for each run. Set `run` in the handoff to the ID your collaborator should reproduce. After restoring the files, they can run the recorded command and compare accuracy.
5. **Prepare the paper.** Keep `accuracy.pdf` and `accuracy.tex` together in `publications/figures/` and link the paper notes to the experiment record. Select the code, configurations and figures in `tools/release-files.txt` for [public export](template/docs/README.md#public-export).

## Further reading

- **Project setup and maintenance** · [Initialization options](docs/README.md#initialization-options) · [Pin a template revision](docs/README.md#pin-a-template-revision) · [Update a project](docs/README.md#update-a-project) · [Maintain the template](docs/README.md#maintenance)
- **Research workflow** · [Research layout](template/docs/README.md#research-layout) · [Cloud recovery](template/docs/README.md#cloud-recovery) · [Checks](template/docs/README.md#checks) · [Public export](template/docs/README.md#public-export)
