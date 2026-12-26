# 科研项目模板

[English](README.en.md) · [快速开始](#快速开始) · [模板手册](docs/README.md) · [生成后的项目手册](template/docs/README.md)

用 [Copier](https://copier.readthedocs.io/) 创建独立的 Python 科研仓库，让研究者和 AI Agent 能从论文图表追溯到实验配置，换台机器接着做，并在投稿时单独导出可公开的文件。

## 从研究问题到论文

假设你在比较两种学习率。几周后，合作者想知道论文里的曲线用了哪份数据、怎样复算，以及哪些文件可以随论文公开。

```mermaid
flowchart LR
    A["文献与假设"] --> B["数据与评测方案"]
    B --> C["对照实验"]
    C --> D["论文与图表"]
    D --> E["公开快照"]
    C --> F["保存数据与检查点"]
    F -->|换机恢复| C
```

| 要回答的问题 | 在生成的项目里怎么做 |
| --- | --- |
| 两组实验只改了学习率吗？ | 在 `configs/` 对比两份配置，用同一份 `benchmarks/` 评测方案，在 `experiments/` 记录指标和复算命令。 |
| 换人或换机器后从哪里继续？ | 把进度写入 `docs/handoff.json`。接手人用 `make status` 查看下一步，用 `make resume` 从外部存储校验并恢复已保存的文件。 |
| 论文里的曲线来自哪次运行？ | 从论文笔记链接到实验记录，把图和同名 LaTeX 源文件保存在 `publications/figures/`。用 `make check` 检查链接、图表来源和代码。 |
| 怎样公开代码和图表？ | 在 `tools/release-files.txt` 逐项选定文件，测试后导出独立目录。内部笔记和 Git 历史默认留在原仓库。 |

[查看学习率对照实验的组织示例](docs/README.md#学习率对照实验)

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

## 继续阅读

- **创建和维护项目** · [初始化选项](docs/README.md#初始化选项) · [更新已有项目](docs/README.md#更新项目) · [维护模板](docs/README.md#维护模板)
- **日常研究** · [研究目录](template/docs/README.md#研究目录) · [云端接力](template/docs/README.md#云端接力) · [提交前检查](template/docs/README.md#提交前检查) · [开源导出](template/docs/README.md#开源导出)
