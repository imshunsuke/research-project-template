# 模板使用手册

[English](#english) · [生成项目的完整指南](../template/docs/README.md) · [返回首页](../README.md)

[初始化选项](#初始化选项) · [固定模板版本](#固定模板版本) · [研究示例](../README.md#学习率对照实验) · [云端验收](#云端验收) · [开源导出](#导出开源版本) · [更新项目](#更新项目) · [维护模板](#维护模板)

## 创建项目

首次使用请从[首页的快速开始](../README.md#快速开始)下载模板。准备 Git、Bash、Make、Python 3 和 [uv](https://docs.astral.sh/uv/)，在模板根目录执行下列命令。请选择模板仓库之外的新目录或空目录。

```sh
./scripts/init_project.sh ../my-project --name "My Research Project" --slug my-project
cd ../my-project
make check
```

### 初始化选项

[初始化脚本](../scripts/init_project.sh)调用 [research-init](../bin/research-init)。默认创建独立 Git 仓库并配置提交钩子。仅当初始化前目标目录（除 `.git` 外）和 Git 暂存区都为空且仓库没有提交时，脚本才会自动暂存文件并创建首个提交。项目名称用于笔记标题，slug 决定发行名称，Python 包名默认将连字符换成下划线，也可用 `--package-name` 单独指定。

- 用 `--author`、`--description` 和 `--python-version` 指定作者、描述和 Python 版本，默认版本为 3.12。
- 新项目包含 `benchmarks/` 和 `examples/`。`models/` 已列入白名单，默认不生成。需要共享或发布模型信息时，按[项目手册](../template/docs/README.md#研究目录)自行创建。
- 用 `--interactive` 交互填写参数，或用 `--vcs-ref` 选择模板提交。
- 补齐缺失文件时请沿用原来的名称、slug 和包名。升级模板请按[更新项目](#更新项目)操作。
- `--force` 会覆盖同名模板文件。若脚本跳过首个提交，请用 `git status` 核对文件，按[提交前检查](../template/docs/README.md#提交前检查)登记获批的 Markdown 路径，再逐项暂存并提交。
- `--no-git-init` 跳过建仓和初始提交。检查依赖 Git，运行检查前需先建仓。

首次在新路径或空目录（允许已有 `.git`）创建项目时，脚本先在临时目录生成文件和 `uv.lock`。如果 Copier 或 `uv lock` 失败，修正报错后直接重试，无需 `--force`。已有项目的补文件和覆盖操作仍在原目录进行。

## 固定模板版本

团队要用同一版模板创建多个项目时，在干净的模板仓库根目录取得当前提交的完整 Git 哈希，并用 `--vcs-ref` 指定它。

```sh
template_rev="$(git rev-parse HEAD)"
./scripts/init_project.sh ../pinned-study --name "Pinned Study" --vcs-ref "$template_rev"
```

把 `template_rev` 的值分享给团队。即使主分支有了新提交，其他人仍可将同一个哈希传给 `--vcs-ref`。在生成项目的 `.copier-answers.yml` 中，`_src_path` 标识模板来源，`_commit` 记录所用版本。实验记录还应单独注明运行时科研项目自身的 Git 提交。

## 云端验收

新项目生成并提交 `uv.lock`。初始化会优先把模板的 HTTPS 或 SSH Git 地址写入 `.copier-answers.yml` 的 `_src_path`。共享前确认该地址和 `_commit` 对其他机器可用。若模板只有本地路径，先将来源改为团队可访问的 Git 地址。

按[云端接力](../template/docs/README.md#云端接力)接入平台。在空环境克隆远端分支，检查依赖安装、进度读取、数据与检查点恢复、复算结果和 Git 状态。模板 CI 用合成数据演练，项目验收还需在目标平台验证真实存储权限与指标。

新项目包含[长实验入口](../template/docs/README.md#让计算节点跑长实验)。本地 `make check` 从两个独立克隆验证编排和取回。GitHub Actions 还会启动临时用户服务，检查断开提交进程、去重、停止、从检查点恢复和独立复算。部署验收需在目标节点验证一次私网审批、登录结束后继续运行、换机取回和哈希检查。CI 不使用私有网络或真实凭据。

## 导出开源版本

生成的项目用于内部研发。公开版通过 `tools/release-files.txt` 逐文件导出。内部维护 `publications/figures/`，公开 README 需要的图片可映射到公开根目录的 `figures/`，无需在内部另存一份。按[项目手册的开源导出步骤](../template/docs/README.md#开源导出)检查链接、安装测试并导出。

## 更新项目

在模板仓库检出要推广的已审核提交。先合并模板，再让各项目引用可以从主分支取回的完整提交号。若通过压缩或变基合并，先按合并后的提交号重新预览。命令只读本地版本，不自动拉取、提交或推送。先看每个项目的模板版本、项目提交和工作区状态。项目已有改动时，请从该项目的目标分支另建干净工作树。

```sh
bin/research-update status ../my-project ../existing-project
bin/research-update update ../my-project
bin/research-update update ../my-project --apply
```

`update` 在临时克隆里用 Copier 做三方合并，列出改动。加 `--apply` 才把通过检查的差异写入项目评审分支。保留 `.copier-answers.yml`，遇到冲突、来源不匹配或版本分叉时停止。需要手工合并时只在独立分支运行 `uvx copier@9.19.2 update --defaults --vcs-ref <完整提交号>`。检查差异和依赖，必要时运行 `uv lock`。用 `bash scripts/setup.sh` 和新克隆复验，按项目分别提 PR。

**已有自定义目录的项目**可先用 `bin/research-update attach ../existing-project` 预览，再加 `--apply`。仅新增 Copier 版本记录、[产物快照工具](../template/tools/research_snapshot.py)和[测试](../template/tests/test_research_snapshot.py)。后续也用 `update`，不接管项目自己的目录、CI、依赖和实验入口。用项目已安装 PyYAML 的 Python 跑 `python3 -m unittest discover -s tests -p test_research_snapshot.py`，再按[产物核验步骤](../template/docs/README.md#核验已提交的产物)检查真实文件。

**已有项目接入长实验**　在 `attach` 或 `update` 命令后加 `--jobs`，核对预览再加 `--apply`。Copier 记住此次选择，后续普通更新会保留它。若项目有目录白名单，单独登记 `tools/research_job`。自定义布局沿用自己的 Makefile，用 `python -m tools.research_job plan`、`python -m tools.research_job submit --target local` 验收，再按[长实验手册](../template/docs/README.md#让计算节点跑长实验)切换到节点。先把代码提交到评审分支，再改一份 YAML 发起任务。

旧项目如有根目录 `figures/`，请将图表和对应的 LaTeX 源文件一起移到 `publications/figures/`，更新内部引用并移除空目录。原来公开的 `figures/plot.png` 可改用 `publications/figures/plot.png -> figures/plot.png` 保持公开链接不变。运行 `make check`，提交后再运行 `make release-check`。

## 维护模板

[template/](../template/) 是生成内容的来源。[copier.yml](../copier.yml) 定义参数。根目录的 `docs/` 说明如何维护模板，[template/docs/](../template/docs/) 是使用者生成后看到的手册。新增目录时同步更新目录白名单和初始化测试。基准、模型和示例的内部格式由具体项目选择。

提交 PR 前执行 `make check`。它会调用 [scripts/check.sh](../scripts/check.sh)，检查脚本和 Python 语法，运行模板测试，再生成项目，重新克隆并执行安装、恢复测试和工作区检查。[GitHub Actions](../.github/workflows/check.yml) 使用同一入口。

## English

[Back to the overview](../README.en.md) · [Generated project guide](../template/docs/README.md#english)

[Initialization options](#initialization-options) · [Pin a template revision](#pin-a-template-revision) · [Research example](../README.en.md#comparing-learning-rates) · [Cloud setup](#cloud-setup) · [Public export](#public-export) · [Update a project](#update-a-project) · [Maintenance](#maintenance)

### Create a project

Follow the [quick start](../README.en.md#quick-start) to clone the template. Install Git, Bash, Make, Python 3 and [uv](https://docs.astral.sh/uv/). Run these commands from the template root with a new or empty destination outside this repository.

```sh
./scripts/init_project.sh ../my-project --name "My Research Project" --slug my-project
cd ../my-project
make check
```

### Initialization options

The [initializer](../bin/research-init) sets up Git and hooks. It stages files and creates a baseline commit only in a repository without commits when both the original directory (apart from `.git`) and the Git index are empty. The slug supplies the distribution name and its hyphens become underscores in the default import name. Override the import name with `--package-name`.

- Use `--author`, `--description` and `--python-version` (default 3.12), or `--interactive`. Select a revision with `--vcs-ref`.
- To fill in missing files, reuse the original name, slug and package name. For template upgrades, follow [Update a project](#update-a-project).
- `--force` overwrites matching template files. If the initial commit is skipped, review `git status`, [register approved Markdown paths](../template/docs/README.md#checks), then stage and commit only the files you intend to track.
- With `--no-git-init`, initialize Git before running checks.

New projects include `benchmarks/` and `examples/`. The optional `models/` directory is already on the allowlist. Create it only when sharing or publishing model metadata, as described in the [project guide](../template/docs/README.md#research-layout).

For a new path or an empty directory (apart from `.git`), the initializer prepares the project and `uv.lock` in a temporary directory. If Copier or `uv lock` fails, fix the error and retry without `--force`. Existing projects are still updated in place.

### Pin a template revision

To create several projects from the same template revision, start in a clean template checkout and pass the full Git commit hash to `--vcs-ref`.

```sh
template_rev="$(git rev-parse HEAD)"
./scripts/init_project.sh ../pinned-study --name "Pinned Study" --vcs-ref "$template_rev"
```

Share the value of `template_rev` with your team. They can pass that same hash to `--vcs-ref` even after the main branch advances. In the generated project, `.copier-answers.yml` records the template source in `_src_path` and its revision in `_commit`. Record the research project's own Git commit separately for each experiment.

### Cloud setup

New projects track `uv.lock`. Before sharing, confirm the Git origin recorded in `.copier-answers.yml` and the selected revision are accessible from another machine. Replace any local template path with a shared Git URL. Follow [cloud recovery](../template/docs/README.md#cloud-recovery) on the intended platform and verify real storage access and a known result.

### Public export

The generated project is the internal workspace. Use `tools/release-files.txt` to publish selected files in a separate snapshot. Keep figures in `publications/figures/` and map reviewed images to the public `figures/` directory. Follow the [public export guide](../template/docs/README.md#public-export) to validate links, test the installation and export.

The [long job guide](../template/docs/README.md#long-jobs) covers detached node execution, checkpoint recovery and verified readback. CI tests the Linux user service with synthetic data. Validate approval and cross-client retrieval separately on the deployed node.

### Update a project

To update, synchronize the template if it is local. In a clean generated repository keep `.copier-answers.yml`, run `uvx copier update --defaults`, review the merge and run `uv lock` if the lockfile is missing or dependencies changed. Commit the lockfile and run `bash scripts/setup.sh`.

For a reproducible rollout, pin a commit reachable from the merged template branch. After a squash or rebase, preview the merged revision again. From a reviewed template checkout, compare exact revisions with `bin/research-update status ../my-project ../existing-project`. Preview `bin/research-update update ../my-project` and add `--apply` on a clean review branch to apply a conflict-free patch. Keep `.copier-answers.yml`. Check dependency changes, update `uv.lock` if needed, run setup, verify a new clone and open a PR for each project. The tool never commits or pushes.

Projects with their own layout can use `bin/research-update attach ../existing-project` first. Review the preview and repeat with `--apply`. This scope adds only Copier answers, the [snapshot tool](../template/tools/research_snapshot.py) and its test. Subsequent updates keep that scope. Use Python with PyYAML to run `python3 -m unittest discover -s tests -p test_research_snapshot.py`.

Add `--jobs` to `attach` or `update` to opt into the compute tools as well. Review the preview and rerun with `--apply`. Future updates remember the choice. Register `tools/research_job` in project directory checks if needed. This profile preserves the existing Makefile. After committing on a review branch run `python -m tools.research_job submit --target local` to test the example.

If a project still has a top-level `figures/`, move figures and their LaTeX sources together to `publications/figures/`. Update internal references and remove the empty directory. A mapping such as `publications/figures/plot.png -> figures/plot.png` preserves the public URL. Run `make check`, commit and run `make release-check`.

### Maintenance

Edit [Copier settings](../copier.yml) and [template files](../template/). Keep directory approvals and initialization tests in sync. The [project guide](../template/docs/README.md#english) covers everyday use. Run `make check` before a PR. The [same check as CI](../scripts/check.sh) validates syntax, runs template tests, generates a project, clones it again and verifies setup, synthetic recovery and a clean working tree.
