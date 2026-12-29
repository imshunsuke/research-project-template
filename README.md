# 科研项目模板

[English](README.en.md) · [快速开始](#快速开始) · [科研示例](#学习率对照实验) · [模板手册](docs/README.md) · [生成后的项目手册](template/docs/README.md)

用 [Copier](https://copier.readthedocs.io/) 创建独立的 Python 科研仓库，让研究者和 AI Agent 能从论文图表追溯到实验配置，换台机器接着做，并在投稿时单独导出可公开的文件。

## 从研究问题到论文

论文里的一条曲线，几个月后还能复算吗？把数据划分、评测方法和运行命令记在同一个项目里，合作者就能顺着论文笔记找到对应实验。

[论文贡献与证据](template/docs/README.md#论文贡献与证据) 列出了评测基准、方法、模型、系统与实证研究各自要回答的问题和交付清单。可以先记录观察，再决定论文的贡献。

在生成项目的 [research.yaml](template/docs/README.md#配置贡献验收) 里组合贡献类型，用 `make research-plan` 查看证据清单，`make check` 自动验收。

```mermaid
flowchart LR
    A["文献与假设"] --> B["数据与评测方案"]
    B --> C["对照实验"]
    C --> D["论文与图表"]
    D --> E["公开快照"]
    C --> F["保存数据与检查点"]
    F -->|换机恢复| C
```

用 `make check` 检查代码、笔记链接和图表源文件。换机器时，`make resume` 可以从外部存储校验并恢复已保存的文件。准备投稿时，按清单导出公开文件，内部笔记和 Git 历史默认留在原仓库。

## 快速开始

准备 Git、Bash、Make、Python 3 和 [uv](https://docs.astral.sh/uv/)。下面的命令会下载模板，再在它旁边创建一个名为 `lr-study/` 的科研项目。

```sh
git clone https://github.com/imshunsuke/research-project-template.git
cd research-project-template
./scripts/init_project.sh ../lr-study --name "Learning Rate Study" --slug lr-study
cd ../lr-study
make check
make status
```

初始化会创建独立的 Git 仓库，提交 `uv.lock` 并配置提交钩子。首次运行 `make status` 会提示你记录第一条假设。使用 Obsidian 时，将 `lr-study/` 作为库打开，从 `1 Learning Rate Study.md` 进入数据集、实验和论文索引。

## 创建项目后，文件放在哪里？

运行上面的命令后，你会看到两个并排的文件夹。`research-project-template/` 存放模板，日常研究在 `lr-study/` 里进行。打开它，主要会用到下面这些地方。

```text
lr-study/
├── 1 Learning Rate Study.md   从这里打开研究索引
├── research/
│   ├── literature/            登记参考文献
│   ├── notes/                 写阅读笔记
│   └── explorations/          记录初步想法和试验
├── datasets/                  记录数据来源、许可和划分
├── benchmarks/                定义评测方法和指标
├── configs/                   保存每组实验的参数
├── src/lr_study/              编写可复用的 Python 代码
├── scripts/                   放运行实验的脚本
├── experiments/               记录对照实验、结果和复算命令
├── publications/
│   ├── papers/                写论文
│   └── figures/               放论文插图和对应的 LaTeX 源文件
└── docs/handoff.json          写下已验证的结论和下一步
```

## 学习率对照实验

**把学习率从 `0.001` 降到 `0.0003`，验证集准确率会提高吗？** 以下示例展示如何在 `lr-study/` 中组织这项研究。训练数据和训练脚本由你提供。

1. **写下假设。** 在 `experiments/1.2 Experiments.md` 记录问题、对照组和评价指标。在 `docs/handoff.json` 写下目标和下一步，用 `make status` 查看交接内容。
2. **固定比较条件。** 在 `datasets/` 记录数据划分，在 `benchmarks/` 定义准确率的计算方法。准备 `configs/baseline.yaml` 和 `configs/lower-lr.yaml`，保持模型、数据划分、随机种子和训练轮数一致，只改学习率。
3. **运行并记录。** 把训练逻辑放在 `src/lr_study/`，按[实验入口约定](template/docs/README.md#代码与本地文件)编写 `scripts/train.py`。提交代码和配置后分别运行两组实验，在实验索引中并列记录 Git 提交、配置、命令和实测值。
4. **交给合作者复算。** 按[保存实验](template/docs/README.md#保存实验)为两次运行分别创建清单。把要复算的运行编号写入交接记录的 `run` 字段。合作者按[换机验收](template/docs/README.md#换机验收)恢复文件，再执行记录的命令核对准确率。
5. **整理图表并发布。** 将 `accuracy.pdf` 和 `accuracy.tex` 放在 `publications/figures/`，从论文笔记链接到实验记录。按[开源导出](template/docs/README.md#开源导出)在 `tools/release-files.txt` 中选定可以公开的代码、配置和图表。

## 继续阅读

- **创建和维护项目** · [初始化选项](docs/README.md#初始化选项) · [固定模板版本](docs/README.md#固定模板版本) · [更新已有项目](docs/README.md#更新项目) · [维护模板](docs/README.md#维护模板)
- **日常研究** · [研究目录](template/docs/README.md#研究目录) · [云端接力](template/docs/README.md#云端接力) · [提交前检查](template/docs/README.md#提交前检查) · [开源导出](template/docs/README.md#开源导出)
