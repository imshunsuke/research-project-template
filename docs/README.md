# 模板使用手册

[English](#english) · [生成项目的完整指南](../template/docs/README.md) · [返回首页](../README.md)

## 创建项目

首次使用请从[首页的快速开始](../README.md#快速开始)下载模板。准备 Git、Bash、Make、Python 3 和 [uv](https://docs.astral.sh/uv/)，在模板根目录执行下列命令。请选择模板仓库之外的新目录或空目录。

[初始化选项](#初始化选项) · [研究示例](#学习率对照实验) · [云端验收](#云端验收) · [开源导出](#导出开源版本) · [更新项目](#更新项目) · [维护模板](#维护模板)

```sh
./scripts/init_project.sh ../my-project --name "My Research Project" --slug my-project
cd ../my-project
make check
```

### 初始化选项

[初始化脚本](../scripts/init_project.sh)调用 [research-init](../bin/research-init)。默认创建独立 Git 仓库，配置提交钩子并生成首个提交。项目名称用于笔记标题，slug 决定发行名称，Python 包名默认将连字符换成下划线，也可用 `--package-name` 单独指定。

- 用 `--author`、`--description` 和 `--python-version` 指定作者、描述和 Python 版本，默认版本为 3.12。
- 新项目包含 `benchmarks/` 和 `examples/`。`models/` 已列入白名单，默认不生成。需要共享或发布模型信息时，按[项目手册](../template/docs/README.md#研究目录)自行创建。
- 用 `--interactive` 交互填写参数，或用 `--vcs-ref` 选择模板提交。
- 补齐缺失文件时请沿用原来的名称、slug 和包名。升级模板请按[更新项目](#更新项目)操作。
- `--force` 会覆盖同名模板文件。如果目标仓库还没有提交，默认的首次提交也会纳入目录中原有且未被 Git 忽略的文件。
- `--no-git-init` 跳过建仓和初始提交。检查依赖 Git，运行检查前需先建仓。

## 学习率对照实验

以[快速开始](../README.md#快速开始)创建的 `lr-study/` 为例。假设你想检验，把学习率从 `0.001` 降到 `0.0003` 能否提高验证集准确率。下列实验文件由研究者按需创建，模板不附带训练数据和训练脚本。

1. **写下假设。** 在 `experiments/1.2 Experiments.md` 记录问题、对照组和评价指标。先在 `docs/handoff.json` 写下目标和下一步，用 `make status` 确认接手人会看到什么。
2. **固定比较条件。** 在 `datasets/` 记录同一份数据划分，在 `benchmarks/` 定义准确率的计算方法。准备 `configs/baseline.yaml` 和 `configs/lower-lr.yaml`，保持模型、随机种子和训练轮数一致，只改学习率。
3. **运行并记录。** 把训练逻辑放在 `src/lr_study/`，按[实验入口约定](../template/docs/README.md#代码与本地文件)编写 `scripts/train.py`。提交代码和配置后分别运行两组实验，在实验索引中并列记录提交、配置、命令和实测值。
4. **交给合作者复算。** 按[保存实验](../template/docs/README.md#保存实验)为两次运行分别创建清单。把要复算的运行编号写入交接记录的 `run` 字段。合作者按[换机验收](../template/docs/README.md#换机验收)恢复文件，再执行记录的命令核对准确率。
5. **整理图表并发布。** 将 `accuracy.pdf` 和 `accuracy.tex` 放在 `publications/figures/`，从论文笔记链接到实验记录。按[开源导出](#导出开源版本)选择可以公开的代码、配置和图表。

## 云端验收

新项目生成并提交 `uv.lock`。初始化会优先把模板的 HTTPS 或 SSH Git 地址写入 `.copier-answers.yml` 的 `_src_path`。共享前确认该地址和 `_commit` 对其他机器可用。若模板只有本地路径，先将来源改为团队可访问的 Git 地址。

按[云端接力](../template/docs/README.md#云端接力)接入平台。在空环境克隆远端分支，检查依赖安装、进度读取、数据与检查点恢复、复算结果和 Git 状态。模板 CI 用合成数据演练，项目验收还需在目标平台验证真实存储权限与指标。

## 导出开源版本

生成的项目用于内部研发。公开版通过 `tools/release-files.txt` 逐文件导出。内部维护 `publications/figures/`，公开 README 需要的图片可映射到公开根目录的 `figures/`，无需在内部另存一份。按[项目手册的开源导出步骤](../template/docs/README.md#开源导出)检查链接、安装测试并导出。

## 更新项目

在生成的项目里确认 `git status --short` 没有输出，保留 `.copier-answers.yml`，运行 `uvx copier update --defaults`。检查三方合并的差异和冲突，检查依赖变更，缺少锁文件或依赖有变动时运行 `uv lock` 并提交 `uv.lock`，再执行 `bash scripts/setup.sh`。

旧项目如有根目录 `figures/`，请将图表和对应的 LaTeX 源文件一起移到 `publications/figures/`，更新内部引用并移除空目录。原来公开的 `figures/plot.png` 可改用 `publications/figures/plot.png -> figures/plot.png` 保持公开链接不变。运行 `make check`，提交后再运行 `make release-check`。

## 维护模板

[template/](../template/) 是生成内容的来源。[copier.yml](../copier.yml) 定义参数。根目录的 `docs/` 说明如何维护模板，[template/docs/](../template/docs/) 是使用者生成后看到的手册。新增目录时同步更新目录白名单和初始化测试。基准、模型和示例的内部格式由具体项目选择。

提交 PR 前执行 `make check`。它会调用 [scripts/check.sh](../scripts/check.sh)，检查脚本和 Python 语法，运行模板测试，再生成项目，重新克隆并执行安装、恢复测试和工作区检查。[GitHub Actions](../.github/workflows/check.yml) 使用同一入口。

## English

[Back to the overview](../README.en.md) · [Generated project guide](../template/docs/README.md#english)

[Initialization options](#initialization-options) · [Research example](#example-comparing-learning-rates) · [Cloud setup](#cloud-setup) · [Public export](#public-export) · [Update a project](#update-a-project) · [Maintenance](#maintenance)

### Create a project

Follow the [quick start](../README.en.md#quick-start) to clone the template. Install Git, Bash, Make, Python 3 and [uv](https://docs.astral.sh/uv/). Run these commands from the template root with a new or empty destination outside this repository.

```sh
./scripts/init_project.sh ../my-project --name "My Research Project" --slug my-project
cd ../my-project
make check
```

### Initialization options

The [initializer](../bin/research-init) sets up Git, hooks and a baseline commit. The slug supplies the distribution name and its hyphens become underscores in the default import name. Override the import name with `--package-name`.

- Use `--author`, `--description` and `--python-version` (default 3.12), or `--interactive`. Select a revision with `--vcs-ref`.
- To fill in missing files, reuse the original name, slug and package name. For template upgrades, follow [Update a project](#update-a-project).
- `--force` overwrites matching template files. If the destination has no commits, the default initial commit also includes pre-existing files that Git does not ignore.
- With `--no-git-init`, initialize Git before running checks.

New projects include `benchmarks/` and `examples/`. The optional `models/` directory is already on the allowlist. Create it only when sharing or publishing model metadata, as described in the [project guide](../template/docs/README.md#research-layout).

### Example comparing learning rates

Use the `lr-study/` project from the [quick start](../README.en.md#quick-start). Does reducing the learning rate from `0.001` to `0.0003` improve validation accuracy? You supply the training data, code and experiment files for this example.

1. **State the hypothesis.** Record the question, baseline and metric in `experiments/1.2 Experiments.md`. Write the goal and next step in `docs/handoff.json` and run `make status` to preview the handoff.
2. **Control the comparison.** Document the data split in `datasets/` and the accuracy calculation in `benchmarks/`. Create `configs/baseline.yaml` and `configs/lower-lr.yaml`. Keep the model, seed and epoch count fixed and vary only the learning rate.
3. **Run both configurations.** Put training logic in `src/lr_study/` and the entry point in `scripts/train.py`. Commit the code and configurations before running them. Record each commit, configuration, command and measured accuracy side by side in the experiment index.
4. **Hand off a run.** Follow [cloud recovery](../template/docs/README.md#cloud-recovery) to save a separate manifest for each run. Set `run` in the handoff to the ID your collaborator should reproduce. After restoring the files, they can run the recorded command and compare accuracy.
5. **Prepare the paper.** Keep `accuracy.pdf` and `accuracy.tex` together in `publications/figures/` and link the paper notes to the experiment record. Select the code, configurations and figures for [public export](#public-export).

### Cloud setup

New projects track `uv.lock`. Before sharing, confirm the Git origin recorded in `.copier-answers.yml` and the selected revision are accessible from another machine. Replace any local template path with a shared Git URL. Follow [cloud recovery](../template/docs/README.md#cloud-recovery) on the intended platform and verify real storage access and a known result.

### Public export

The generated project is the internal workspace. Use `tools/release-files.txt` to publish selected files in a separate snapshot. Keep figures in `publications/figures/` and map reviewed images to the public `figures/` directory. Follow the [public export guide](../template/docs/README.md#public-export) to validate links, test the installation and export.

### Update a project

To update, synchronize the template if it is local. In a clean generated repository keep `.copier-answers.yml`, run `uvx copier update --defaults`, review the merge and run `uv lock` if the lockfile is missing or dependencies changed. Commit the lockfile and run `bash scripts/setup.sh`.

If a project still has a top-level `figures/`, move figures and their LaTeX sources together to `publications/figures/`. Update internal references and remove the empty directory. A mapping such as `publications/figures/plot.png -> figures/plot.png` preserves the public URL. Run `make check`, commit and run `make release-check`.

### Maintenance

Edit [Copier settings](../copier.yml) and [template files](../template/). Keep directory approvals and initialization tests in sync. The [project guide](../template/docs/README.md#english) covers everyday use. Run `make check` before a PR. The [same check as CI](../scripts/check.sh) validates syntax, runs template tests, generates a project, clones it again and verifies setup, synthetic recovery and a clean working tree.
