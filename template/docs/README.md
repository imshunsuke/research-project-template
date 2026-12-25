# 项目手册

[English](#english) · [研究目录](#研究目录) · [提交前检查](#提交前检查)

## 开始使用

从项目根目录运行以下命令。首次克隆后，初始化脚本会准备 uv、Python、项目依赖和 Git 钩子，并运行检查。已有环境可直接运行 `make check`。

```sh
./scripts/setup.sh
```

[Codespaces 和 Dev Containers](../.devcontainer/) 会自动执行同一脚本。使用 Obsidian 时，把项目根目录作为库打开，从根目录的编号主页进入数据集、实验和论文索引。[obsidian.yaml](../obsidian.yaml) 和 `tools/lint/graph-nodes.txt` 由团队共享，个人设置留在 `.obsidian/`。

## 研究目录

按当前要回答的问题找位置。下面的文件名是示例，项目可以自定格式。

1. **已有工作解决了什么？** [文献索引](../research/literature/README.md) 只登记链接，例如 `- Author (2026-01-01). [Title](https://example.org)`。按栏目内日期倒序排列，同一网址只登记一次。Git 默认忽略此目录中除 README.md 外的新增文件。阅读分析写入 [notes/](../research/notes/)，下载的 PDF 可留在本地 `tmp/`。
2. **能复现吗？值得继续吗？** 在 [reproductions/](../research/reproductions/) 按上游项目保存版本、命令、预期与实测差异。在 [explorations/](../research/explorations/) 按方向和试验记录问题、设计、结果、局限与下一步。探索可以独立留档。
3. **怎样衡量能力？** [benchmarks/](../benchmarks/) 保存测试集版本、划分清单、评分协议和指标定义。例如 `benchmarks/task-v1.yaml` 固定评测范围。评分实现放在 [src/](../src/)，每次跑出的分数记在实验目录。
4. **用什么训练？** [datasets/](../datasets/) 记录数据来源、构造、许可和训练划分。用 `datasets/manifests/` 保存清单，原始数据放在 `datasets/raw/` 或 `datasets/<名称>/raw/`。训练前核对训练样本和基准测试样本是否重叠。
5. **用哪个模型？** 直接调用已有模型时，在 [configs/](../configs/) 的实验配置中记录模型 ID、版本和调用参数。根目录的 `models/` 是可选目录，默认不生成，已在白名单中。需要跨实验复用模型信息或发布模型时，可直接创建 `models/baseline.yaml`，记录版本、权重地址、校验值和加载参数。权重存放在外部，加载代码放在 `src/`。
6. **结论来自哪次运行？** [experiments/](../experiments/) 按正式假设记录对照、指标、配置、结果与复算命令。例如一项对比实验同时引用上面的基准和模型版本，保留汇总结果，引用前期探索路径。
7. **别人如何上手？** [examples/](../examples/) 放调用公开接口的最小可运行示例和小型非敏感输入。将运行命令和预期输出写在本手册。正式批量任务从 [scripts/](../scripts/) 启动，通用实现放在 `src/`。
8. **如何交付？** [论文索引](../publications/papers/) 关联正文与实验，其他报告放在 [reports/](../publications/reports/)。[figures/](../figures/) 中的图表应同时保留同名 LaTeX 源文件、标题和渲染成品。Markdown 引用成品。

## 代码与本地文件

- [utils/](../utils/) 放底层工具，核心包可依赖它。不要改写 `sys.path` 或 `PYTHONPATH`。独立工具放在 [tools/](../tools/)，回归测试放在 [tests/](../tests/)。示例只调用项目公开接口，核心包不依赖示例。
- 实验入口使用 PEP 723 元数据和 `run_from_config`。将运行配置放在根目录的 [configs/](../configs/) 中，按 YAML 文件名去掉扩展名传参。试验目录可保存配置快照。
- [Git 忽略规则](../.gitignore) 按文件名和路径匹配。缓存放在 `tmp/`，运行日志放在 `logs/`，密钥放在 `.env` 或 `secrets/`。常见权重、MLflow 和 W&B 运行文件默认忽略。保留脱敏配置、数据清单、实验结果和论文图表。已跟踪文件不会自动移除，提交前检查 `git diff --cached`。

## 提交前检查

运行 `make check`，或用 `make lint` 和 `make test` 单独排查。[GitHub Actions](../.github/workflows/) 通过 `scripts/check.sh` 执行本地检查，GitLab CI 检查合并请求。

- 新增目录要逐层登记到`tools/lint/allowed-directories.txt`。新增 Markdown 路径经明确批准后写入 `git rev-parse --git-path info/approved-markdown-paths` 返回的文件，GitLab 合并请求使用 `APPROVED_MARKDOWN_PATHS_FILE`。
- [检查工具](../tools/lint/) 会核对模块依赖、代码注释、笔记层级、链接、文献顺序、图表源文件和图谱。源码仅保留首行 shebang 和合法的 PEP 723 脚本元数据注释。按报错中的路径和行号修复，再运行检查。
- 更新模板前先让工作区保持干净。保留 `.copier-answers.yml`，运行 `uvx copier update --defaults`，检查合并差异后重新执行 `make check`。

## English

[Research layout](#research-layout) · [Checks](#checks)

Run `./scripts/setup.sh` from the project root after cloning. It prepares uv, Python, dependencies and Git hooks, then runs checks. Codespaces and Dev Containers run it automatically. Open the root as an Obsidian vault. Share `obsidian.yaml` and the graph node list. Keep `.obsidian/` local.

## Research layout

- **Prior work.** Store dated links in the [literature index](../research/literature/README.md), newest first within each section. Use `- Author (2026-01-01). [Title](https://example.org)` once per URL. Git ignores new files other than README.md here. Put analysis in `research/notes/` and downloaded PDFs in local storage.
- **Early evidence.** Use `research/reproductions/<project>/` for upstream versions, commands and observed differences. Archive small trials under `research/explorations/<topic>/<study>/` with the question, design, findings, limitations and next decision.
- **Evaluation.** [benchmarks/](../benchmarks/) defines frozen test splits, versions, protocols and metrics. Put scoring code in `src/`. [datasets/](../datasets/) records training data sources, licenses and splits. Check for overlap with test samples.
- **Models.** When calling an existing model, record its ID, revision and parameters in the experiment configuration under [configs/](../configs/). The optional top-level `models/` directory is already on the allowlist and is omitted by default. To share metadata across experiments or publish a model, create `models/baseline.yaml` with the revision, weight URL, checksum and loading options. Keep weights in external storage and loading code in `src/`.
- **Evidence.** In `experiments/`, cite the benchmark, model and configuration versions alongside the hypothesis, controls, results and replay command. Keep source data in `datasets/raw/` and manifests in `datasets/manifests/`.
- **Usage.** [examples/](../examples/) contains minimal runnable examples using the public package and small non-sensitive inputs. Document commands and expected outputs here. Use `scripts/` with PEP 723 and `run_from_config` for experiment entry points. Pass a YAML stem from the root `configs/` directory.
- **Publication.** Put papers and reports in `publications/`. Keep editable LaTeX with captions beside rendered figures and tables. Embed the rendered assets in Markdown.

## Checks

Run `make check` or isolate failures with `make lint` and `make test`. GitHub Actions uses `scripts/check.sh`. GitLab runs merge request checks. Register new directories in `tools/lint/allowed-directories.txt`. After explicit approval, list new Markdown paths in the file returned by `git rev-parse --git-path info/approved-markdown-paths` or in the GitLab file variable `APPROVED_MARKDOWN_PATHS_FILE`.

Keep scratch data in `tmp/`, logs in `logs/`, and credentials in `.env` or `secrets/`. Review staged changes for embedded secrets. [Ignore rules](../.gitignore) only affect untracked files. On a clean tree, keep `.copier-answers.yml`, run `uvx copier update --defaults`, review the merge and rerun checks.
