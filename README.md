# 科研项目模板

[中文](README.md) | [English](README.en.md)

这是一个可复用的 [Copier](https://copier.readthedocs.io/) 模板，从 WDM 中提取与具体课题无关的工程约束，生成干净的科研仓库基线。

使用 Copier，是为了让生成后的项目之后可以运行 `uvx copier update --defaults`。首次初始化不需要填写 Copier 参数。

## 前置条件

- Git
- [uv](https://docs.astral.sh/uv/)（`uvx` 用于运行 Copier 和隔离的 lint 环境）
- 与 `python_min_version` 匹配的 Python（默认 `3.12`；`uv` 会自动管理或下载）

## 创建新项目

在本仓库中运行：

```sh
./scripts/init_project.sh /path/to/my-project --name "My Research Project" --slug my-research-project
```

`./bin/research-init` 是同一个初始化入口。如果省略目标目录，则使用当前目录。

可选参数：

- `--author "Team Name"`
- `--description "Short description"`
- `--python-version 3.12`
- `--interactive`（交互填写 Copier 答案）
- `--force`（覆盖非空目录中已有的模板文件）
- `--no-git-init`（跳过 `git init`、hook 配置和初始基线提交）

重复运行初始化脚本会补齐缺失文件；除非传入 `--force`，否则不会覆盖已有文件。

也可以直接调用 Copier：

```sh
uvx copier copy /path/to/research-project-template /path/to/my-project
```

## 研究记录放在哪里

在 `research/notes/` 整理已有研究，在 `research/reproductions/<项目>/` 复现他人的结果，在 `research/explorations/<方向>/<试验>/` 小规模验证自己的想法。探索完成后可以独立留档。需要系统验证假设时，再在 `experiments/` 登记正式实验。

## 更新已有项目

生成后的项目会把模板来源记录在 `.copier-answers.yml`。在生成项目的 Git 仓库内、且工作区干净时运行：

```sh
uvx copier update --defaults
```

Copier 会做三方合并，因此本地新增和修改（例如 `configs/*.yaml` 和 `research/notes/*.md`）会保留，同时更新模板约束。

## 云端工作区引导与 CI

生成后的项目包含可重建的云端工作区、引导脚本和 CI 定义，不含本机路径、凭据、数据集或模型权重：

- `.devcontainer/devcontainer.json`：GitHub Codespaces / Dev Container 定义，使用 `mcr.microsoft.com/devcontainers/python:<python_min_version>`（默认 `3.12`）和 `uv` feature；容器创建时通过 `postCreateCommand` 自动执行 `bash scripts/setup.sh`
- `scripts/setup.sh`：Codespaces（`postCreateCommand`）与任意全新云端或本地检出共用的幂等引导脚本；检查或安装 `uv`，确保目标 Python 版本和来自 `tools/lint/ci-requirements.txt` 的 `.venv` 依赖，配置 Git hooks，并运行 `make check`
- `scripts/check.sh`：结构、链接、文献、笔记、图表、lint 和测试的统一本地与 CI 入口
- `.github/workflows/check.yml`：在 `push` 和 `pull_request` 时运行的 GitHub Actions，使用 Python `3.12`（或配置的 `python_min_version`）和 `uv`，执行与本地相同的 `bash scripts/check.sh`
- `.gitlab-ci.yml`：保留给 GitLab `merge_request_event` 流水线

模板仓库自身也会在 `push` 和 `pull_request` 时运行 `.github/workflows/check.yml`。该工作流安装 Python `3.12`，确认 Copier 可用，并执行 `bash scripts/check.sh`。

## 哪些内容不进入 Git

生成项目的 [Git 忽略规则](template/.gitignore)按路径和文件名生效。原始数据放在 `datasets/raw/`，清单放在 `datasets/manifests/` 或使用原始数据旁的 `manifest.json`。运行日志放在 `logs/`。脱敏配置、实验结果、论文图表及源文件可以正常提交。

规则只影响尚未跟踪的文件，无法识别写进普通配置的密钥。提交前请检查暂存内容。

- `.venv/` 和 Python 缓存（`__pycache__/`、`.pytest_cache/`、`.ruff_cache/`、`.mypy_cache/`）
- `.obsidian/`（本地 Obsidian 工作区状态；共享设置放在 `obsidian.yaml`）
- 根目录的 `tmp/` 存放可丢弃的临时文件。Copier 生成项目时会创建它，重新克隆后运行 `scripts/setup.sh` 会补建它。
- 凭据、API key 和 `.env` 密钥
- 原始数据集、模型权重和实验跟踪输出（`mlruns/`、`mlartifacts/`）
- 操作系统元数据（`.DS_Store`）

## 生成项目中的检查

在生成后的项目内运行：

```sh
make lint
make test
make check
bash scripts/check.sh
```

也可以单独运行检查：

- `python3 tools/lint/check_directories.py` — 目录白名单（`tools/lint/allowed-directories.txt`）
- `python3 tools/lint/check_links.py` — Markdown 内部链接，以及图片和附件链接
- `python3 tools/lint/check_note_tree.py` — 编号笔记层级、本地 Markdown 链接、文献索引排序，以及笔记中不允许出现参考文献标题
- `python3 tools/lint/check_visual_sources.py` — 渲染后的图/表/PDF 必须有同名可编辑 `.tex` 源文件，并检查 booktabs/caption（排除 `research/literature/*.pdf`）
- `python3 tools/lint/check_graph.py --repository` — `obsidian.yaml` 结构、固定的 `revision`、`tools/lint/graph-nodes.txt` 完整性，以及 `.obsidian/` 的 Git 隔离
- `python3 tools/lint/check_architecture.py` — Python 包分层边界（`utils` -> `src/<pkg>` -> `tools` -> `scripts`/`tests`），禁止 `sys.path`/`PYTHONPATH` 改写，禁止导入环
- `uv run --no-project --python 3.12 --with-requirements tools/lint/comment-requirements.txt python tools/lint/check_comments.py` — 禁止代码注释（shebang 和 PEP 723 脚本元数据除外）
- `python3 tools/lint/check_markdown_approval.py` — 新增 Markdown 路径需要明确批准

如果检查在非 Git 仓库中运行，会停止并提示：

```
当前目录不是 Git 仓库
需要先运行 git init，或者从模板初始化项目
当前检查因此没有继续执行
```

## 模板仓库检查

在本模板仓库中运行：

```sh
make check
```

该命令会检查模板、运行模板测试、在临时目录初始化空项目，并运行生成项目的 `scripts/check.sh`。

## 未纳入的课题专用规则

以下 WDM 专用规则有意**不**放入本模板，仅在具体课题需要时再添加：

- Benchmark 轨迹布局、`task-metadata.json` 和 `BenchRun` rollout harness（`check_benchmark.py`）
- Decision-point 数据集和问题 YAML 结构（`check_dataset.py`）
- 模型注册表、`model.yaml` 和 Git LFS 指针/过滤规则（`check_models.py`、`check_lfs_changes.py`、`.lfsconfig`）
- 实验配置矩阵和表格词汇检查（`check_experiment_configs.py`、`check_table_vocab.py`）
- 内部 skill 副本镜像（`check_skill_copies.py`）以及 WDM 专用的 `d4c-portrait-graph` 设置
