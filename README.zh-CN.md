# OrgBench v1 Preview

**OrgBench 评测的是 AI 智能体组成的组织。** 模型、题目、容器和时间全部固定，只改变组织。组织分几个部门：**做题部**负责解题，
**改进部**（递归自我改进，RSI）在题与题之间修改组织，可选的**财务部**和**审计部**让组织守预算、守审计规则。各部门之间还有分工、
共用工具和**规矩书**，也就是组织的官僚体系，里面的常设规矩对每条命令都生效。交上来的成果由程序评分；预算和审计的结论再把分数
变成合规分。

本仓库是技术报告描述的 v1 Preview：

- **111 道题**，分四类，改编自 ProgramBench、LoLBench、RoadmapBench 和一个社区 Lean 4 引理库；每道题有部件清单，并通过了准入检查
  （见[题目集](#题目集)）；
- **运行环境**：完整的命令行智能体在同一个断网工作区里同时干活；命令桥按规矩书执行规则；共用工具；工作区快照；
  题与题之间可以由改进者修改组织；
- **实验工具**：各组同时跑的登记式对照，以及报告用到的统计脚本。

Preview 不是排行榜。目前还没有任何组织跑完全部 111 道题，报告里多数对照每格只跑了一次。技术报告：*OrgBench: Benchmarking
Organizations of AI Agents on Long Engineering and Proof Tasks*（[PDF](https://www.hongyidu.ai/orgbench/OrgBench-v1-preview.pdf)，arXiv
链接稍后补上）。主页：<https://www.hongyidu.ai/orgbench/zh/>。

OrgBench 属于 Agentic Sociology 研究系列，系列的立场论文是 *Agentic Sociology: Relations and Institutions for Productive Agent
Systems*（Du and You, 2026，[doi:10.5281/zenodo.24875903](https://doi.org/10.5281/zenodo.24875903)）。

English: [README.md](README.md).

## 环境要求

- Python 3.12 及以上
- Docker（Windows 和 macOS 用 Docker Desktop，Linux 用 Docker Engine）
- Harbor 0.24.0（随本包安装）
- 成员和改进者用 Claude Code（`claude`）或 Google 的 Antigravity CLI（`agy`），模型权限自备

## 安装

```bash
python -m venv .venv
.venv/bin/pip install -e .          # Windows: .venv\Scripts\pip install -e .
```

以下命令都在仓库根目录运行，`PY` 指这个环境里的 Python。

## 不调用模型的检查

```bash
$PY -m orgbench_preview tasks                        # 列出自带的两道玩具题
$PY -m orgbench_preview check-task tasks/toy-stats   # Harbor 跑参考解和空白提交：应分别大于 0 和等于 0
$PY scripts/check_exec_cleanup.py                    # 成员的命令结束后容器里不留进程（约 75 秒）
$PY -m unittest discover tests                       # 单元测试
```

任何 `run` 命令加 `--dry` 就用替身成员演练一遍：题目、Harbor 和 Docker 真跑，不调用模型。

## 题目集

题目内容归各自的来源所有，不复制进本仓库。`tasksets/preview-v1/` 只放 OrgBench 自己加的文件（部件清单、题目设置、哥德巴赫题的
评分环境），来源的每个文件都记下官方地址、固定版本和 SHA-256。脚本按这些信息一字节不差地重建准入时的题目文件夹：

```bash
$PY scripts/get_tasks.py --list                          # 111 道题，附我们测过的单成员分数
$PY scripts/get_tasks.py programbench/mdbook goldbach/*  # 取部分题
$PY scripts/get_tasks.py                                 # 全部（约 2 GB），放进 tasks-preview/
$PY scripts/get_tasks.py --check roadmapbench/*          # 用校验和核对已有的文件夹
```

| 类别 | 来源和许可证 | 题数 | 组织要做什么 | 怎么评分 |
|---|---|---|---|---|
| ProgramBench | arXiv 2605.03546，MIT | 48 | 只给可执行文件和手册，重写出行为相同的程序 | 隐藏的行为测试，按通过比例 |
| LoLBench | arXiv 2609.37143，MIT | 16 | 在大型系统里实现一份改动提案 | 新增测试，按通过比例 |
| RoadmapBench | arXiv 2605.15846，MIT | 39 | 按目标逐个实现下一个版本 | 每个目标的测试，加权 |
| 引理树 | goldbach-proofs，Apache-2.0 | 8 | 用 Lean 4 证明一棵互相依赖的引理树 | Lean 逐条检查 |

容器镜像在题目第一次运行时按摘要拉取（引理树按题目里的 Dockerfile 现场构建）。题目文件夹里有隐藏测试和参考解；Harbor 不会给成员，
任何解题的程序都不能读它们。九条准入条件见 [docs/admission.zh-CN.md](docs/admission.zh-CN.md)，题源怎么选、怎么切分见
[docs/frontier-sources.zh-CN.md](docs/frontier-sources.zh-CN.md)。

## 运行一个组织

三个 Gemini 成员加对比工具，做一道 ProgramBench 题，30 分钟：

```bash
$PY -m orgbench_preview run --mode solve --tasks tasks-preview/programbench/mdbook \
    --members 3 --member-cli agy --model gemini-4-hydrogen-high \
    --time-limit 1800 --keep-going --rules strict-compare --snapshot-every 300
```

换成 Claude Code 成员：去掉 `--member-cli agy`，`--model` 给 Claude 的模型 id。

可以改变的东西：

- **成员**：`--members N`，或者在 harness 的 `pipeline.json` 里写带分工的团队；
- **部门**：`--departments finance,audit`，配合 `--budget memory_mb=…,cpu_sec=…,disk_mb=…,gpu_sec=…,tokens=…` 和 `--audit on`；
  `org-structure` 模式在同一预算下比较只有做题部、加财务部、加审计部、两个都加四种结构（[docs/organization.zh-CN.md](docs/organization.zh-CN.md)）；
- **规矩书**：`--rules 名字[+名字]`，取自 `rulebooks/`：`relic-pre` 和 `relic-post`（一个真实智能体组织改革前后的规矩，
  翻译成编程团队可用的形式）、`relic-pre-guidance` 和 `relic-pre-gates`（改革前那本只留指导、只留强制的两半）、`tools-first`、
  `plan-and-compare`、`plan-and-check`、`strict-compare`、`owner-gates`、`finance-gates`、`separation-of-duties`。
  一条规则可以是指导、拒绝、要求先做某事，或者等成员或负责人批准；每次判定都有记录；
- **工具**：规矩书放进成员容器的程序，比如 `strict-compare` 的 `compare.py`；
- **题与题之间的变化**：`improve`、`joint-keep`、`joint-clear`、`joint-reset` 几种模式让改进者在两次尝试之间修改 harness 仓库；
  `rule-learning` 让它写规则。各模式和开关见 [docs/modes.zh-CN.md](docs/modes.zh-CN.md)，规矩模式（`ladder`、`rule-learning`、
  `owner-wait`）见 [docs/bureaucracy.zh-CN.md](docs/bureaucracy.zh-CN.md)，可选的财务和审计部门见
  [docs/organization.zh-CN.md](docs/organization.zh-CN.md)。

每次运行写出 `runs/<UTC 时间>-<模式>/`：配置、每次尝试一行记录、各版 harness、成员的输出流和命令、Harbor 的作业文件夹和报告。

## 登记式对照

`scripts/run_plan.py` 按报告里的规程跑对照：先写好各组、题目、预测和判定规则，连同代码版本登记，再跑第一组；每一组块在同一道题上
同时跑所有组；已有的结果不重跑；每组块开跑前读一次模型额度。`scripts/analyze_arms.py` 算配对统计，`scripts/grade_snapshots.py`
和 `scripts/grade_program_snapshots.py` 算随时间变化的分数。

## 模型权限

- Claude Code 成员：`--route auto`（默认）在 `~/.claude/settings.json` 设了 `ANTHROPIC_BASE_URL` 和 `ANTHROPIC_AUTH_TOKEN`
  时用它们，否则用当前环境变量；`--route subscription` 用 CLI 自己的 claude.ai 登录。令牌由 CLI 通过辅助程序读取，不写进文件、
  日志或容器。
- Gemini 成员：`--member-cli agy` 加 agy 的模型 id；`agy usage` 显示剩余额度。
- 所有 CLI 只加载项目设置，个人的 hooks 和插件不会生效。报告里的金额是按用量算的标价。

## 已知限制

- 报告里的运行都在 Windows 加 Docker Desktop 上完成。Linux 上能安装、单元测试通过，但还没有在 Linux 上重跑带模型的实验。
- Harbor 0.24 的 Docker 环境不限制 `storage_mb`；磁盘紧张时用 `--disk-floor 路径=GiB` 拒绝开跑。
- 一次运行里的尝试逐个进行；`run_plan.py` 会并行跑一个组块里的各组。

## 引用

```bibtex
@misc{orgbench2026preview,
  title  = {{OrgBench}: Benchmarking Organizations of {AI} Agents on Long Engineering and Proof Tasks},
  author = {Du, Hongyi},
  year   = {2026},
  note   = {Technical Report, v1 Preview},
  url    = {https://github.com/Hongyi-Du/orgbench-v1-preview}
}
```

## 许可证

代码采用 MIT 许可证（[LICENSE](LICENSE)）。题目沿用各来源的许可证，其中的项目保留各自的许可证，见 [NOTICE](NOTICE)。
