# 项目手册

[English](#english) · [云端接力](#云端接力) · [研究目录](#研究目录) · [提交前检查](#提交前检查) · [开源导出](#开源导出)

## 开始使用

从项目根目录运行以下命令。首次克隆后，初始化脚本会准备 uv、Python、项目依赖和 Git 钩子，并运行检查。已有环境可直接运行 `make check`。

```sh
./scripts/setup.sh
```

[Codespaces 和 Dev Containers](../.devcontainer/) 会自动执行同一脚本。使用 Obsidian 时，把项目根目录作为库打开，从根目录的编号主页进入数据集、实验和论文索引。[obsidian.yaml](../obsidian.yaml) 和 `tools/lint/graph-nodes.txt` 由团队共享，个人设置留在 `.obsidian/`。

## 云端接力

换一台空机器，打开新对话。接手人应能从远端分支看懂进度，取回同一批数据，并复算一个已知结果。

- [Codex Cloud](https://learn.chatgpt.com/docs/environments/cloud-environments) 关联仓库，在环境准备阶段执行 `bash scripts/setup.sh`，测试并发布环境。依赖变更后更新环境并用新任务验证。
- [Grok Build](https://docs.grok.com/build/agents-window/cloud-agent/configuration-in-code) 单仓库云环境使用 [.cursor/environment.json](../.cursor/environment.json)。确认环境指向默认分支上的这个文件。
- [Antigravity Remote Agents](https://antigravity.google/docs/remote-agents/) 使用 [.agents/environment.json](../.agents/environment.json)。可用 `/env-setup` 检查，项目级脚本无需重复安装。

三者共用同一安装脚本。准备 Bash、Git、Make 和下载依赖所需的网络。环境快照用于加速。把代码、配置、`uv.lock`、实验清单和[交接记录](handoff.json)通过 PR 同步到 Git。用 `goal`、`verified`、`next` 写清目标、已验证结论与下一条命令，`tracker` 可链接 Issue 或 Linear。没有保存实验时 `run` 留为 `null`。并行任务各用独立分支和运行编号。

### 让计算节点跑长实验

先提交代码和依赖。一次只改 [一份 YAML](../configs/research-job.yaml)。`make job-plan` 在本机列出编号和要发送的内容。先用 `make job-submit JOB_TARGET=local` 在前台算一次，示例对 1 到 2048 求平方和，预期为 2865409024。

把 `ID` 换成完整运行编号。只有远程提交、查询、停止、续跑和取回需要审批。

1. `make job-probe` 校验私网路由和主机公钥，`make job-submit` 提交并返回编号。
2. 换机后用 `make job-status RUN=ID` 查询。需要暂停时用 `make job-cancel RUN=ID`，已有检查点会保留。中断后用 `make job-resume RUN=ID` 继续。
3. `make job-fetch RUN=ID` 取回 YAML、结果和回执，`make job-verify RUN=ID` 离线核对已下载文件。

**一次性接入**　SSH 模式要求已有兼容的审批网关。Codex Cloud 私有环境通过托管 TCP 代理访问节点的 22 端口。设置 `SPARK_SERVICE_HOST`、`SPARK_SSH_USER` 和在独立渠道核实的 `SPARK_SSH_HOSTKEY`（Ed25519 公钥）。在手机上核对操作、编号前缀和时长后批准。每次连接使用临时密钥，`JOB_MINUTES` 默认 2 分钟，只限制登录。审批允许以该账号启动登录结束后仍运行的代码，只提交审查过的入口。模板不配置网络、网关和设备权限。

**节点要求**　Linux、Python 3.10+、用户级 systemd 和已启用的 lingering。节点本机可用 `JOB_TARGET=systemd`。默认 Python 为系统环境，也可将 `environment` 设为已准备好的 `~/.local/share/research-envs/<名称>/bin/python` 对应的名称。CUDA 示例还需空闲的 NVIDIA 显卡、驱动和 nvcc。显卡忙时拒绝本次运行，空闲检查无法替代共享机器的调度器。

**接入自己的实验**　按[示例](../tools/research_job/example.py)实现 `run(job)`。用 `params` 配置参数，`versions` 记录模型和数据版本。只传 YAML、入口、`sources` 列出的源码和执行器，合计最多 8 MiB。不要包含凭据。数据预先放在节点上，用安装了 PyYAML 的 Python 在节点项目里运行 `python -m tools.research_job stage /path/to/input`，把返回的哈希写入 `inputs`。通过 `job.inputs` 读取校验过的文件。在 `job.work` 写入 `outputs` 列出的文件。定期调用 `job.checkpoint(step, path)` 保存完整进度，包括需要恢复的随机状态。重启时读取 `job.previous` 和 `job.step`。

**断线与交接**　保存完整编号。相同提交和输入重复提交只返回已有状态。先查询，仍在运行就让它继续。节点重启或进程退出后手动续跑，沿用冻结的代码和配置，环境变化或检查点损坏会报错。无检查点时重新开始需显式使用 `python -m tools.research_job resume --run ID --from-start`。独立重复实验请更改 `name` 或种子。

**产物**　SSH 任务保存在节点私有目录 `~/.local/share/research-jobs`。`runs/<编号>/` 保存代码、计划、状态、检查点索引与 `attempt-*/run.log`，`sha256/` 保存按内容去重的文件。节点本机模式可用仓库外的私有目录 `RESEARCH_STORE`（0700）。换机取回到全新的 `~/.local/share/research-results/<编号>`。把编号、完成时的 `receipt_sha256` 和指标记入实验评审。可用 `python -m tools.research_job fetch --run ID --receipt-sha256 HASH --checkpoint --dest /new/path` 同时取回最后一个检查点，按文件大小预留登录时间。节点磁盘损坏仍可能丢失原件，长期归档使用下文的独立存储。

### 核验已提交的产物

小型结果和图表随 Git 走。提交后，用项目的 Python 记录本次选中的配置、输入清单和结果，换机后用同一份记录复核。示例路径要换成实际文件。工具只读这些文件，自动记录归档提交、模板版本、已提交的 `uv.lock` 以及各文件的字节数和 SHA-256。

```sh
python3 tools/research_snapshot.py record trial-01.json --config configs/trial.yaml \
  --input datasets/manifests/split.json --output experiments/trial/result.json
python3 tools/research_snapshot.py verify trial-01.json --checkout
python3 tools/research_snapshot.py restore trial-01.json ../trial-01-recovered
```

保留清单，交接时将其随结果一起评审，存放在对应实验目录。后续版本会变化，去掉 `--checkout` 只核对清单指定的 Git 提交。`restore` 只写入全新的目录。缺少历史时先取回对应提交。归档提交记录文件当时的版本，实验运行时的代码和数据版本还要由实验程序记录。Git LFS 指针不能证明权重原件可用。

### 保存实验

在平台配置 `RESEARCH_STORE`，所有接手人使用同一项目专属位置。可选仓库外已挂载的持久目录绝对路径，或 `s3://bucket/project`。后者需要 [AWS CLI](https://docs.aws.amazon.com/cli/latest/reference/s3/cp.html) 和运行阶段的对象存储访问权限。使用 [Cloudflare R2](https://developers.cloudflare.com/r2/examples/aws/aws-cli/) 时配置 S3 端点和区域 `auto`。优先由平台按需签发短期凭据，恢复只需读取。安装和 CI 使用合成数据，无需真实凭据。

原始输入、检查点和未跟踪的结果保存在外部。先提交实际运行的代码、配置和锁文件。工作区干净后，对已写完的文件执行以下命令。各文件参数可重复，至少提供一个文件。这里假设实验已产生示例中的文件。

```sh
.venv/bin/python -m tools.artifacts save trial-01 --config configs/trial.yaml \
  --input datasets/raw/sample.csv --checkpoint tmp/runs/step.json --output tmp/runs/result.json
```

工具逐个上传并读回校验，在 `experiments/manifests/trial-01.json` 记录提交、相对路径和 SHA-256。只保存显式指定且未跟踪的文件。用新编号保存下一次进度。更新交接记录，将 `run` 设为 `"trial-01"`，连同清单提交并推送。确认远端可访问后再释放机器。未上传的临时文件会随机器消失。

### 换机验收

在没有旧缓存的环境中克隆交接分支，注入同一存储的读权限，执行以下命令。

```sh
bash scripts/setup.sh
make status
make resume
git status --porcelain
```

- `make status` 显示进度与原始提交。无运行记录时跳过 `make resume`。`make recovery-check` 可单独演练合成数据恢复，已纳入 `make check`。
- `make resume` 先检查配置、锁文件和全部对象，再恢复缺失文件。内容冲突时保留现有文件并报错。预留暂存空间，目标文件系统需支持硬链接。可用 `.venv/bin/python -m tools.artifacts verify trial-01` 仅读回校验，或将 `verify` 换成 `restore` 恢复指定记录。
- 最后一条命令应无输出。对照清单核实代码版本，按交接记录运行项目自己的复算或续跑命令，核对预期指标和容差，在 PR 记录提交、运行编号和实测值。工具只恢复文件，实验程序需要自行支持读取检查点。
- 公开导出排除交接记录、运行清单和云端配置。分享结果时另行审核文件名、数据许可和访问权限。

## 论文贡献与证据

在研究主页写下想回答的问题，在实验索引里为每条主张设计检验。贡献可以待定、组合或转向。以下五类按论文要证明的内容组织，调研、复现、探索和正式实验则按工作阶段[归档](#研究目录)。不用为每类贡献建目录。

### 配置贡献验收

在根目录 `research.yaml` 中组合 `benchmark`、`method`、`model`、`system`、`empirical`。方向未定时保留 `contributions: []`。以下示例只填了一个证据项。

```yaml
contributions: [benchmark, empirical]
training: false
evidence:
  leakage:
    path: experiments/split-audit.json
    finding: 按来源分组后，训练集与测试集没有重复样本。
```

1. 运行 `make research-plan` 查看合并去重后的证据清单。每项填写一句实际发现（包括负结果）和一个相对仓库根目录的文件路径。用 Git 跟踪非空报告或外部产物清单，不要提交原始数据和权重。
2. 运行 `make research-check` 单独验收。选择贡献后，缺项会阻止 `make check`、初始化检查和 CI 通过。转向后可以保留旧证据，只验收当前要求。检查只验证记录与文件，实验设计、结论和证据质量仍需人工复核。
3. 实际训练时设 `training: true`，追加训练数据、配方与计算成本。模型论文始终需要这些来源记录，复用已有训练结果也可提供清单。无需创建 `models/`。此配置不会启动实验。

### Benchmark Paper（评测基准）

验收项为 `annotation_quality`, `data_split`, `leakage`, `baselines`。

新任务、数据或协议能测出什么差异？

- 关键证据包括标注一致性、划分依据、泄漏排查、可复跑的基线。
- 交付标注指南、划分清单、评分脚本、基线结果。

### Method Paper（方法）

验收项为 `baselines`, `matched_budget`, `ablations`, `applicability`。

哪个改动带来提升？什么条件下有效？

- 关键证据包括同数据同预算的公平对照、组件消融、失效条件。
- 交付方法实现、对照配置、消融表。

### Model Paper（模型）

验收项为 `training_data`, `recipe`, `compute_cost`, `capabilities`, `model_revision`。

在多少算力下，训练带来了哪些能力？

- 关键证据包括数据来源与配比、训练配方、计算成本、分能力评测。
- 交付数据清单、训练配置、成本记录、模型卡与权重版本。

### System Paper（系统）

验收项为 `end_to_end`, `reliability`, `latency`, `cost_per_task`。

在真实负载下能否可靠完成任务？

- 关键证据包括端到端成功率、故障恢复、尾延迟、单次成本。
- 交付运行入口、负载脚本、可靠性与性能报告。

### Empirical Study（实证研究）

验收项为 `question`, `controls`, `robustness`, `failure_cases`, `limitations`。

观察到的规律或能力局限在何时成立？

- 关键证据包括控制混杂变量，跨划分或模型检验稳健性，分析失败案例。
- 交付研究问题与变量表、复算脚本、反例和结论边界。

例如，固定模型版本、题目和解码参数，只交换选项顺序，比较同一道题的答案变化，再换数据集复核。即使不训练模型、不提出算法，这项实证研究也可以独立成文。若随后提出校正方法，保留原发现，另用未参与探索的样本做公平对照和消融，检验方法是否有效。

## 研究目录

按当前要回答的问题找位置。下面的文件名是示例，项目可以自定格式。

1. **已有工作解决了什么？** [文献索引](../research/literature/README.md) 只登记链接，例如 `- Author (2026-01-01). [Title](https://example.org)`。按栏目内日期倒序排列，同一网址只登记一次。Git 默认忽略此目录中除 README.md 外的新增文件。阅读分析写入 [notes/](../research/notes/)，下载的 PDF 可留在本地 `tmp/`。
2. **能复现吗？值得继续吗？** 在 [reproductions/](../research/reproductions/) 按上游项目保存版本、命令、预期与实测差异。在 [explorations/](../research/explorations/) 按方向和试验记录问题、设计、结果、局限与下一步。探索可以独立留档。
3. **怎样衡量能力？** [benchmarks/](../benchmarks/) 保存测试集版本、划分清单、评分协议和指标定义。例如 `benchmarks/task-v1.yaml` 固定评测范围。评分实现放在 [src/](../src/)，每次跑出的分数记在实验目录。
4. **用什么训练？** [datasets/](../datasets/) 记录数据来源、构造、许可和训练划分。用 `datasets/manifests/` 保存清单，原始数据放在 `datasets/raw/` 或 `datasets/<名称>/raw/`。训练前核对训练样本和基准测试样本是否重叠。
5. **用哪个模型？** 直接调用已有模型时，在 [configs/](../configs/) 的实验配置中记录模型 ID、版本和调用参数。根目录的 `models/` 是可选目录，默认不生成，已在白名单中。需要跨实验复用模型信息或发布模型时，可直接创建 `models/baseline.yaml`，记录版本、权重地址、校验值和加载参数。权重存放在外部，加载代码放在 `src/`。
6. **结论来自哪次运行？** [experiments/](../experiments/) 按正式假设记录对照、指标、配置、结果与复算命令。例如一项对比实验同时引用上面的基准和模型版本，保留汇总结果，引用前期探索路径。
7. **别人如何上手？** [examples/](../examples/) 放调用公开接口的最小可运行示例和小型非敏感输入。将运行命令和预期输出写在本手册。正式批量任务从 [scripts/](../scripts/) 启动，通用实现放在 `src/`。
8. **如何交付？** [论文索引](../publications/papers/) 关联正文与实验，其他报告放在 [reports/](../publications/reports/)。[figures/](../publications/figures/) 中的图表应同时保留同名 LaTeX 源文件、标题和渲染成品。Markdown 引用成品。

## 代码与本地文件

- [utils/](../utils/) 放底层工具，核心包可依赖它。不要改写 `sys.path` 或 `PYTHONPATH`。独立工具放在 [tools/](../tools/)，回归测试放在 [tests/](../tests/)。示例只调用项目公开接口，核心包不依赖示例。
- 实验入口使用 PEP 723 元数据和 `run_from_config`。将运行配置放在根目录的 [configs/](../configs/) 中，按 YAML 文件名去掉扩展名传参。试验目录可保存配置快照。
- [Git 忽略规则](../.gitignore) 按文件名和路径匹配。缓存放在 `tmp/`，运行日志放在 `logs/`，密钥放在 `.env` 或 `secrets/`。常见权重、MLflow 和 W&B 运行文件默认忽略。保留脱敏配置、数据清单、实验结果和论文图表。已跟踪文件不会自动移除，提交前检查 `git diff --cached`。

## 提交前检查

运行 `make check`，或用 `make lint` 和 `make test` 单独排查。[GitHub Actions](../.github/workflows/) 运行 `bash scripts/setup.sh` 并核对工作区干净，GitLab CI 检查合并请求。

- 新增目录要逐层登记到 `tools/lint/allowed-directories.txt`。新增 Markdown 路径经明确批准后写入 `git rev-parse --git-path info/approved-markdown-paths` 返回的文件，GitLab 合并请求使用 `APPROVED_MARKDOWN_PATHS_FILE`。
- [检查工具](../tools/lint/) 会核对模块依赖、代码注释、笔记层级、链接、文献顺序、图表源文件和图谱。源码仅保留首行 shebang 和合法的 PEP 723 脚本元数据注释。按报错中的路径和行号修复，再运行检查。
- 保留 `.copier-answers.yml`。在模板仓库用 `bin/research-update update <项目目录>` 预览，核对版本，在干净的评审分支加 `--apply`，检查差异并运行 `make check` 后提交 PR。

## 开源导出

日常协作继续使用当前仓库。准备公开时，在项目根目录从同一个已审核的 Git 提交生成独立目录。导出不会复制 Git 历史、创建远程仓库或推送。

在 `tools/release-files.txt` 中逐文件审核。每行写仓库相对路径，或用 `源路径 -> 目标路径` 调整公开位置。目录和通配符无效。[公开版首页](public/) 的两行映射已内置。要公开示例中的架构图，只需追加第三行。

```text
docs/public/README.md -> README.md
docs/public/README.en.md -> README.en.md
publications/figures/diagram.svg -> figures/overview.svg
```

内部根目录的 README 引用 `publications/figures/diagram.svg`。将同名的 `diagram.tex` 保存在图旁。写入白名单的 `docs/public/` 页面按**导出后的位置**写相对链接。中英文首页可以共用一张图，任选下面一种写法。

```markdown
![架构](figures/overview.svg)
<img src="figures/overview.svg" alt="Overview" width="80%">
```

无需在内部创建根目录 `figures/`。只有列出的文件会导出，公开制图源码时另列 `.tex` 和所需依赖。导出保留 README 原文，在导出目录预览图片。内部仓库的网页预览可能找不到公开路径。

1. 运行 `make check`。工作区检查和提交钩子分别读取工作区与暂存区中的白名单，并从公开引用找到内部图表及源文件。缺少映射时，请先审核图片再补充白名单。文件名大小写须与公开路径一致。
2. 提交后保持已跟踪文件无改动。从同一个 `HEAD` 依次运行以下命令。前两步在临时目录中复查公开链接、安装候选包并运行公开测试。只对可信代码执行测试。
3. 核对导出目录中的中英文首页、图表和文件清单。默认输出到项目同级的 `<项目 slug>-public/`，也可指定其他新目录。父目录须已存在，目标须在项目外且尚不存在。

```sh
make release-check
make release-test
make release-export RELEASE_DIR=../my-project-public
```

默认仅导出中英文公开首页、`pyproject.toml`、初始包的两个 Python 文件、`utils/__init__.py` 和 `tests/test_public.py`。新代码、示例、数据清单和公开 CI 需逐文件加入。内部手册、研究笔记、工具和团队工作流默认留在原仓库。`AGENTS.md`、`CLAUDE.md`、Copier 答案、Obsidian 配置等内部文件即使改名映射也会被拒绝。源和目标均不能匹配 Git 忽略规则，源必须是普通文件。导出前会复查 Markdown 文档里的本地链接和图片，包括 HTML 的 `<a href>` 和 `<img src>`。

**发布前人工审核** 白名单只限定文件范围。请复核作者和描述、凭据、内部地址、许可及数据再分发权限。模板不代选许可证。选定并提交后，将 `LICENSE` 加入白名单。在独立的新仓库发布审核后的目录。更新已有项目时，按上文的 Markdown 审批流程登记两个新增的 `docs/public/` 首页。

## English

[Cloud recovery](#cloud-recovery) · [Research layout](#research-layout) · [Checks](#checks) · [Public export](#public-export)

Run `./scripts/setup.sh` from the project root after cloning. It prepares uv, Python, dependencies and Git hooks, then runs checks. Codespaces and Dev Containers run it automatically. Open the root as an Obsidian vault. Share `obsidian.yaml` and the graph node list. Keep `.obsidian/` local.

## Cloud recovery

Set up Bash, Git, Make and network access for installation. In [Codex Cloud](https://learn.chatgpt.com/docs/environments/cloud-environments), attach the repository, run `bash scripts/setup.sh`, test and publish the environment. Refresh it after dependency changes and check a new task. For single-repository [Grok Build](https://docs.grok.com/build/agents-window/cloud-agent/configuration-in-code) environments, select the committed `.cursor/environment.json`. [Antigravity Remote Agents](https://antigravity.google/docs/remote-agents/) use `.agents/environment.json`. Both run the same setup script.

1. Track the goal, verified findings and next command in [handoff.json](handoff.json). Optionally link an issue in `tracker`. Keep `run` null until a run is saved. Use separate branches and unique IDs for parallel tasks.
2. Set `RESEARCH_STORE` to a persistent absolute directory outside the checkout or `s3://bucket/project` with AWS CLI and scoped runtime credentials. Configure the endpoint and region for [R2](https://developers.cloudflare.com/r2/examples/aws/aws-cli/). Use the same location and read access on the new machine. Keep secrets outside Git.
3. Commit the code, configuration and `uv.lock`. From a clean tree, [save explicit, closed files](#保存实验). Repeat flags for multiple files. The tool reads back each object and records paths, hashes and the Git revision in `experiments/manifests/<run>.json`. Set `run` to that ID and push the handoff and manifest together. Unsaved scratch files are disposable. Private handoff, manifests and agent settings stay out of public exports.
4. Clone the remote branch on a fresh machine. Run `bash scripts/setup.sh`, `make status` and, for a saved run, `make resume`. Check for a clean Git tree. Recovery validates configuration, lock and object hashes before writing missing files. Conflicts stop recovery. Allow temporary disk space and hard links. Use `.venv/bin/python -m tools.artifacts verify RUN` to check storage or `restore RUN` for another ID.
5. Confirm the code revision, then run the project's own checkpoint loader or recomputation command. Record the actual result, expected tolerance and run ID in the PR. Setup includes `make check`. Its synthetic recovery tests also run separately with `make recovery-check` without private data or credentials.

Use [Git snapshots](#核验已提交的产物) for selected tracked files. Run `python3 tools/research_snapshot.py verify trial-01.json` to check the recorded revision. Add `--checkout` to compare working files. Restore to a new directory only. The archive commit identifies the files and does not establish which code originally produced the result. Keep raw data and checkpoints in external storage.

### Long jobs

Commit the code, edit [one YAML](../configs/research-job.yaml) and run `make job-plan`. The CPU example returns 2865409024 with `make job-submit JOB_TARGET=local`. Use `JOB_TARGET=systemd` on a Linux node with a lingering user manager and Python 3.10+. CUDA also requires an idle NVIDIA GPU and nvcc. Only submit reviewed code.

SSH mode requires a compatible approval gateway on private TCP 22 through the managed cloud proxy. Set `SPARK_SERVICE_HOST`, `SPARK_SSH_USER` and an independently verified Ed25519 `SPARK_SSH_HOSTKEY` in the private environment. `make job-probe` checks the pin without requesting login. `make job-submit` requests a short login and starts a detached user service. `JOB_MINUTES` limits the SSH session. Each remote operation needs its own approval. The job continues after disconnect.

On a new client use `make job-status RUN=ID`. Keep running jobs alone. Use `job-cancel` to stop a service and `job-resume` to recover interrupted work from its frozen sources and latest checkpoint. Reuse the full ID. Duplicate submission returns existing state. The CLI requires explicit `resume --run ID --from-start` if there is no checkpoint. Follow the [entry example](../tools/research_job/example.py) to implement checkpoint writing and loading in your own code.

Store inputs on the node with `python -m tools.research_job stage FILE` and pin their hashes under `inputs`. The transfer includes only the YAML and declared sources with the worker. Record dataset and model revisions under `versions`. Preinstall dependencies under `~/.local/share/research-envs/NAME` or use the system Python. Keep secrets out of files. Logs, versions and content-addressed objects stay under `~/.local/share/research-jobs`. Retain the ID and completion receipt digest in the experiment review. `make job-fetch RUN=ID` downloads to a new directory under `~/.local/share/research-results`. `make job-verify RUN=ID` checks it offline. Use `python -m tools.research_job fetch --help` for an expected digest, checkpoint download and destination. Back up irreplaceable files separately.

## Paper contributions and evidence

Write the question in the research index and plan a test for each claim in the experiment index. Leave the contribution open, combine several or change direction. These categories describe what you hope to establish. [File work by stage](#research-layout) across literature review, reproduction, exploration and formal experiments. No extra directories are required.

### Configure research checks

Combine `benchmark`, `method`, `model`, `system` and `empirical` in the root `research.yaml`. Keep `contributions: []` while undecided. This partial example records one finding.

```yaml
contributions: [benchmark, empirical]
training: false
evidence:
  leakage:
    path: experiments/split-audit.json
    finding: No duplicate samples across train and test after grouping by source.
```

1. Run `make research-plan` to list the combined criteria once each. For each criterion record a finding, including negative results, and a repository-relative path to a nonempty Git-tracked report or artifact manifest. Keep raw data and weights outside Git.
2. Run `make research-check` for evidence alone. Missing evidence blocks `make check`, setup and CI once selected. Keep earlier evidence when changing direction. Only active criteria are checked. Review study design, evidence quality and conclusions manually.
3. Set `training: true` to add training data, recipe and compute cost. Model papers always require this provenance, even when citing prior training runs. No `models/` directory is needed. These checks never start experiments.

### Benchmark Paper

Evidence keys are `annotation_quality`, `data_split`, `leakage`, `baselines`.

What distinction does the new task, dataset or protocol reveal?

- Evidence includes annotator agreement, split rationale, leakage checks and reproducible baselines.
- Deliver an annotation guide, split manifest, scorer and baseline results.

### Method Paper

Evidence keys are `baselines`, `matched_budget`, `ablations`, `applicability`.

Which change helps and under what conditions?

- Evidence includes comparisons on matched data and budgets, ablations and failure conditions.
- Deliver an implementation, control configurations and ablation table.

### Model Paper

Evidence keys are `training_data`, `recipe`, `compute_cost`, `capabilities`, `model_revision`.

Which capabilities did training yield at what compute cost?

- Evidence includes data provenance and mixture, training recipe, compute use and capability evaluations.
- Deliver a data manifest, training configuration, cost log, model card and weight revision.

### System Paper

Evidence keys are `end_to_end`, `reliability`, `latency`, `cost_per_task`.

Can the system reliably complete tasks under realistic load?

- Evidence includes end-to-end success, recovery from faults, tail latency and cost per task.
- Deliver a runnable entry point, workload script and reliability and performance report.

### Empirical Study

Evidence keys are `question`, `controls`, `robustness`, `failure_cases`, `limitations`.

When does an observed pattern or limitation hold?

- Evidence includes controls for confounders, robustness across splits or models and failure cases.
- Deliver a research question, variable definitions, analysis script, counterexamples and limits of the claim.

For example, hold the model revision, questions and decoding settings fixed. Shuffle only the answer choices, compare answers by content for each question and repeat on another dataset. This finding can stand alone without training a model or proposing an algorithm. If you later develop a correction, preserve the original finding and test the method with matched controls and ablations on previously unseen examples.

## Research layout

- **Prior work.** Store dated links in the [literature index](../research/literature/README.md), newest first within each section. Use `- Author (2026-01-01). [Title](https://example.org)` once per URL. Git ignores new files other than README.md here. Put analysis in `research/notes/` and downloaded PDFs in local storage.
- **Early evidence.** Use `research/reproductions/<project>/` for upstream versions, commands and observed differences. Archive small trials under `research/explorations/<topic>/<study>/` with the question, design, findings, limitations and next decision.
- **Evaluation.** [benchmarks/](../benchmarks/) defines frozen test splits, versions, protocols and metrics. Put scoring code in `src/`. [datasets/](../datasets/) records training data sources, licenses and splits. Check for overlap with test samples.
- **Models.** When calling an existing model, record its ID, revision and parameters in the experiment configuration under [configs/](../configs/). The optional top-level `models/` directory is already on the allowlist and is omitted by default. To share metadata across experiments or publish a model, create `models/baseline.yaml` with the revision, weight URL, checksum and loading options. Keep weights in external storage and loading code in `src/`.
- **Evidence.** In `experiments/`, cite the benchmark, model and configuration versions alongside the hypothesis, controls, results and replay command. Keep source data in `datasets/raw/` and manifests in `datasets/manifests/`.
- **Usage.** [examples/](../examples/) contains minimal runnable examples using the public package and small non-sensitive inputs. Document commands and expected outputs here. Use `scripts/` with PEP 723 and `run_from_config` for experiment entry points. Pass a YAML stem from the root `configs/` directory.
- **Publication.** Put papers and reports in `publications/` and their figures in [figures/](../publications/figures/). Keep editable LaTeX with captions beside rendered figures and tables. Embed the rendered assets in Markdown.

## Checks

Run `make check` or isolate failures with `make lint` and `make test`. GitHub Actions runs setup and checks for a clean tree. GitLab runs merge request checks. Register new directories in `tools/lint/allowed-directories.txt`. After explicit approval, list new Markdown paths in the file returned by `git rev-parse --git-path info/approved-markdown-paths` or in the GitLab file variable `APPROVED_MARKDOWN_PATHS_FILE`.

Keep scratch data in `tmp/`, logs in `logs/`, and credentials in `.env` or `secrets/`. Review staged changes for embedded secrets. [Ignore rules](../.gitignore) only affect untracked files. On a clean tree, keep `.copier-answers.yml`, run `uvx copier update --defaults`, review the merge and rerun checks.

## Public export

Edit the [public home pages](public/) and `tools/release-files.txt`. Use one exact repository-relative file per line or map a file with `configs/demo.yaml -> configs/example.yaml`. Directories and wildcards are invalid. The initial seven files are the two public READMEs, `pyproject.toml`, the two initial package modules, `utils/__init__.py` and `tests/test_public.py`. Review and list each additional file individually.

Keep `diagram.svg` and `diagram.tex` together in `publications/figures/`. To publish just the image, add `publications/figures/diagram.svg -> figures/overview.svg`. The internal README uses `publications/figures/diagram.svg`. In mapped pages under `docs/public/`, write links relative to each **published location**. Both public READMEs can use `![Overview](figures/overview.svg)` or `<img src="figures/overview.svg" alt="Overview">`. List the source and its dependencies separately if needed.

Run `make check` against the working tree. The commit hook uses the staged manifest and checks the corresponding internal figure sources. Match the case of each published path exactly. Export preserves the README text, so preview images in the exported tree. With a clean tracked tree, use the same reviewed HEAD for all three commands.

1. `make release-check` previews file mappings and checks local Markdown and HTML links and images in a temporary snapshot.
2. `make release-test` installs that revision in an isolated uv environment and runs the exported unittest suite. Only run it on trusted code.
3. `make release-export` creates a sibling directory named `<project-slug>-public`. Override it with `RELEASE_DIR=../my-project-public`. The parent must exist and the new directory must be outside this checkout.

Only regular committed files are eligible. Git-ignored paths and internal files such as `AGENTS.md`, `CLAUDE.md`, Copier answers and Obsidian settings are blocked on both sides of a mapping. Private notes and workflows are omitted by default. No Git history is copied and nothing is published. Review the actual contents, author metadata, credentials and redistribution rights. Choose a license and explicitly include it before publishing the reviewed snapshot in a separate repository. On template updates, follow the Markdown approval process above for both new files under `docs/public/`.
