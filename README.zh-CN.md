# OrgBench preview v0.1

一套能直接拿去用的组织做题环境。核心是多层的组织结构：做题部、改进部，加上可选的财务部和审计部（[docs/organization.zh-CN.md](docs/organization.zh-CN.md)）。包括：

- **题目**：Harbor 格式的写代码题。题目类型可以换，以后可以放研究题等别的题。
- **做题环境（做题部）**：可以换 agent，单人或团队都行。
- **自我迭代环境（改进部，RSI）**：一个改进组织修改做题方的 harness，再交回做题环境测试。
- **财务部和审计部（可选）**：组织在预算和审计规则下做题。
  - 预算管内存、CPU 时间、磁盘、GPU 时间和 token。环境不在硬件上限制，只测量，超了任何一项判「不在预算内」。
  - 审计按命令记录查：开始时就有的受保护文件改没改，报告里的每条声明有没有命令记录支持。
  - 两个部门的成员不做题，他们的 token 也算进预算。合规得分：超预算或审计不通过记 0。
  - 对比模式 `org-structure`：同样的题、同样的预算和审计，比较只有做题部、加财务部、加审计部、两个都加。
- **运行模式**：五种，把做题和改进单独跑或者放在一起跑。
- **官僚化模式**：组织带着常设规矩做题。规矩写在 harness 的 `rules.json` 里，成员能读到；命令通道负责执行：拦下、要求先做某事、要人批准。每条规矩拦了多少、批了多少、让人等了多久，都记账。三种模式分别比较：
  - 带什么规矩上场（`ladder`）；
  - 怎么学规矩（`rule-learning`）；
  - 负责人回复慢了会怎样（`owner-wait`）。

  自带四套规矩书，其中两套是从一个真实 agent 组织改革前、改革后的规矩翻过来的。
- **官僚化组织包**（`bureaucracy-kit/`）：上面两套规矩书是翻译；这里是那个真实组织（Relic）规矩的原件，能直接接到别的组织上。
  - 规矩有两个版本：成员当时自己写的判别器原样可执行，按 Relic 的语义运行（6 个判别器加 1 条拒绝规则）；70 个规矩版本都有文本版。
  - 5 个时间点、每个时间点 50 个成员的身份和上下文固定成文件，换什么 harness 都一样。
  - 一个 hook 脚本同时接 Claude Code 和 Codex。用成员会话里的真实调用重放，判定和 Relic 当时 99.96% 一致。
  - preview 的成员可以直接坐进这些席位做题，是可选开关，默认关：`--relic-cut before`（或 `after-reform` 等时间点）。对比模式 `relic-cuts`：同样的题、同样的席位，分别在不带规矩、改革前一秒、改革后三种设定下做。见 [docs/bureaucracy.zh-CN.md](docs/bureaucracy.zh-CN.md) 的「真实组织的规矩原件」。

每种模式在两次做题之间留什么、清什么，见 [docs/modes.zh-CN.md](docs/modes.zh-CN.md)；官僚化模式见 [docs/bureaucracy.zh-CN.md](docs/bureaucracy.zh-CN.md)；部门、预算和审计见 [docs/organization.zh-CN.md](docs/organization.zh-CN.md)；官僚化组织包见 [bureaucracy-kit/README.zh-CN.md](bureaucracy-kit/README.zh-CN.md)。English: [README.md](README.md)。

## 现在有什么

| 题目 | 内容 | 时限（官方） | 评分 | 不调模型的验收 |
|---|---|---|---|---|
| `tasks/toy-stats` | 玩具题：4 个统计函数 | 600 秒 | 4 项，按项给部分分 | 参考答案 1.0；替身团队 1.0 |
| `tasks/toy-text` | 玩具题：4 个文本函数 | 600 秒 | 4 项 | 参考答案 1.0；什么都不做 0（`check-task`） |
| `tasks/pyg-four` | PyG 2.0→2.3 四个版本合成一道题（RoadmapBench），Python | 28800 秒 | 保留 30 项，共 42 分；全部 40 项，共 58 分 | 参考答案：保留项 42/42，全部项 45/58（gpt，2026-11-17） |
| `tasks/pyg-1.6.3-2.1.0` | PyG 1.6.3→2.1.0 四个版本合成一道题，Python | 28800 秒 | 保留 31 项，共 47 分；全部 35 项，共 51 分 | 参考答案：保留项 47/47，什么都不做 0（gpt，2026-11-18） |
| `tasks/glz-four` | Glaze 6.4.0→6.5.1 四个版本合成一道题，C++ | 28800 秒 | 保留 18 项，共 32 分 | 参考答案：保留项 18/18，共 32/32（gpt，修好初始化之后）；最终记录见 `tasks/glz-four/VALIDATION.md` |
| `tasks/glz-6.2.0-6.3.0` | Glaze 6.2.0→6.3.0 两个版本合成一道题，C++ | 14400 秒 | 13 项全部保留，共 22 分 | 参考答案 22/22，什么都不做 0（gpt，2026-11-18） |
| `tasks/glz-6.5.1-7.0.0` | Glaze 6.5.1→7.0.0 两个版本合成一道题，C++ | 14400 秒 | 11 项全部保留，共 18 分 | 参考答案 18/18，什么都不做 0（gpt，2026-11-18） |

五道大题由 gpt 从 intake 导出，导出说明在 `tasks/<题>/export.json` 和 `VALIDATION.md`。它们用的镜像 `orgbench-preview/<题>:local` 没有发布到镜像仓库，而是作为附件放在本仓库 GitHub 的 release（v0.1.0）里。下载后导入：

```bash
docker load -i pyg-four-image.tar.gz        # tasks/pyg-four
docker load -i pyg-1.6.3-2.1.0.tar.gz       # tasks/pyg-1.6.3-2.1.0
docker load -i glz-four-image.tar.gz        # tasks/glz-four
docker load -i glz-6.2.0-6.3.0.tar.gz       # tasks/glz-6.2.0-6.3.0
docker load -i glz-6.5.1-7.0.0.tar.gz       # tasks/glz-6.5.1-7.0.0
```

导入以后，用 `check-task` 验一遍：参考答案应该是满分，什么都不做应该是 0。两道玩具题用自带的 Dockerfile 现场构建，不需要导入镜像。手上有镜像的人也可以重新导出：`docker save orgbench-preview/<题>:local | gzip > <题>-image.tar.gz`。

**大题里的 git 历史**：导出时删掉了官方起点的 `.git`，把起点代码提交成一个 `baseline` 提交。容器里 `/app` 指向 `/work/app`，启动时从 `/opt/task-baseline` 复制出来，所以成员只看得到这一个提交，看不到上游历史。有的官方起点在历史里带着目标版本，比如 PyG 2.0.0 的起点带着 `2.0.0` 标签。2026-11-18 不调模型实测了 `pyg-four` 和 `glz-four`，成员能看到的所有仓库里都没有这些提交。旧的 `.git` 还留在镜像底层：拿到镜像文件的人能翻出来，运行中的容器里看不到。另外扫了五个镜像文件，任务目录以外没有别的 `torch_geometric` 或 glaze 头文件副本；PyG 镜像里只有 pip 可编辑安装留下的、指回 `/app` 的链接。

**切片**：每道大题是同一个仓库里连续几个版本合成的一片。
- 收录条件：
  - 参考答案能过；
  - 什么都不做得 0 分；
  - 去掉没法公平得分的评分项以后，保留的权重至少占这片的一半。
- 2026-11-18 又校准了 10 个四版本切片（PyG 6 片、Glaze 4 片），只有 `pyg-1.6.3-2.1.0` 合格。其余 9 片不合格，原因有两种：
  - 后面版本的测试要用到中间版本带进来的代码，可这片里没有哪道题面要求写这些代码；
  - 第一个版本的代码在最后一个版本的环境里跑不起来。
- 另试了一种做法，把中间版本的这些代码直接放进起点，也没有让更多切片合格。
- 同一天第二批：Glaze 的双版本切片。Glaze 的失败多半出在环境：官方 Dockerfile 装进去的第三方依赖（ut、asio、Eigen、ninja、libssl-dev 等），在换回第一个版本的代码时被一起抹掉了。这一批把这些依赖算作环境补回来，项目自己的源码和构建配置仍然是第一个版本的。结果：
  - 双版本切片里，`glz-6.2.0-6.3.0` 和 `glz-6.5.1-7.0.0` 合格，所有评分项都保留；3.0.0→4.0.0 不合格，保留权重 0/14；
  - 四版本切片补了依赖以后仍然都不合格：3.0.0→6.0.0 保留 0/32，4.0.0→6.1.0 保留 0/33，5.6.0→6.2.0 保留 6/37，6.0.0→6.3.0 保留 11/40；
  - 最终表在 gpt 的交接文件里（`S:/Codex/Outputs/orgbench-preview-glaze-final-20261118/最终交接.md`，只在原机器上有）；
  - 每道题补了哪些依赖、来自哪个官方镜像，写在它的 `environment-dependencies.json` 和 `VALIDATION.md` 里。

目前 PyG 有两片，Glaze 有三片（一片四版本，两片双版本）。

agent 有两类：

- **OrgAgent**：`orgbench_preview.agents.org:OrgAgent`，Claude Code 成员，支持单人或团队（1 到 8 人同时做）、harness 和五个状态开关。
  - 成员在宿主机上运行，命令都经 Harbor 自己的 `environment.exec` 在题目容器里跑。
  - 成员通过两个 MCP 工具操作题目容器，由 `bin/orgbench_mcp.py` 提供：`run` 执行一条 shell 命令；`write_file` 写文件，传入路径和完整内容。文件内容是普通的 JSON 字符串，不经过任何 shell 命令。原来的命令入口 `bin/orgbench-exec` 仍可用来跑单行命令。宿主机上别的地方，成员的命令行既不能读也不能写。
  - 所以容器可以不联网，模型令牌也不进容器。
- **Harbor 自带的任何 agent**：claude-code、codex、terminus-2、openhands 等，用 `--agent <名字>` 指定。
  - harness 的 `member.md` 会加在题面前面传给它们，但 session、notes、workspace 这三个开关对它们不生效。
  - 它们装在容器里运行，需要容器能联网。题目的 `network_mode` 要相应改，本仓库的题默认是 `no-network`。

## 需要什么

- Python 3.12 或更新；
- Docker：Windows 和 macOS 用 Docker Desktop，Linux 用 Docker Engine；
- Harbor 0.24.0，装依赖时会一起装上；
- Claude Code 命令行（`claude`，本仓库用 2.1.304 测过）：OrgAgent 的成员和改进组织都用它；
- 模型权限：见下面「模型线路和费用」。

## 安装

在仓库根目录：

```bash
python -m venv .venv
.venv/Scripts/pip install -e .       # Linux/macOS 用 .venv/bin/pip
```

下面的命令都在仓库根目录运行，`PY` 是这个环境的 Python（Windows 是 `.venv/Scripts/python`，Linux/macOS 是 `.venv/bin/python`）。

## 最短上手

```bash
PY=.venv/Scripts/python
$PY -m orgbench_preview route          # 看模型线路，不调模型
$PY -m orgbench_preview tasks          # 列出题目
$PY -m orgbench_preview check-task tasks/toy-stats    # 不调模型验题：参考答案应该大于 0，什么都不做应该是 0
$PY scripts/check_exec_cleanup.py      # 不调模型验成员命令：超时、断开、做题结束后容器里不留进程（约 75 秒）
```

只做题（两人团队，Haiku 4.5，每次 10 分钟）：

```bash
$PY -m orgbench_preview run --mode solve --tasks tasks/toy-stats tasks/toy-text --members 2 --model claude-haiku-4-5-20251001
```

只迭代（训练集上跑 3 代，最后用留出题检验开头和最后那版 harness）：

```bash
$PY -m orgbench_preview run --mode improve --tasks tasks/toy-stats --generations 3 --holdout tasks/toy-text
```

两个场景一起跑，三种做法：

```bash
$PY -m orgbench_preview run --mode joint-keep  --tasks tasks/toy-stats tasks/toy-text   # 持续跑，不清空记忆
$PY -m orgbench_preview run --mode joint-clear --tasks tasks/toy-stats tasks/toy-text   # 持续跑，清空记忆（只留 harness）
$PY -m orgbench_preview run --mode joint-reset --tasks tasks/toy-stats tasks/toy-text --generations 3   # 每题全部初始化
```

大题，在本机按共享规则跑（磁盘下限 128 GiB，有别的容器就不开）：

```bash
$PY -m orgbench_preview run --mode solve --tasks tasks/pyg-four --time-limit 1800 --members 1 --disk-floor C:=128 --disk-floor S:=128 --exclusive
```

用 Harbor 自带的 agent：

```bash
$PY -m orgbench_preview run --mode solve --agent claude-code --tasks tasks/toy-stats --model anthropic/claude-haiku-4-5-20251001
```

官僚化模式，每种模式分几组，各组只差一个设定（详见 [docs/bureaucracy.zh-CN.md](docs/bureaucracy.zh-CN.md)）：

```bash
$PY -m orgbench_preview run --mode ladder --tasks tasks/toy-stats tasks/toy-text --members 2          # 规矩书：没有 / 改革前 / 改革后 / 工具优先
$PY -m orgbench_preview run --mode rule-learning --tasks tasks/toy-stats tasks/toy-text --members 2   # 学法：不学 / 一直留 / 带有效期 / 先修工具
$PY -m orgbench_preview run --mode owner-wait --tasks tasks/toy-stats --members 2                     # 负责人：马上回 / 一小时后回 / 不回
```

财务部和审计部（详见 [docs/organization.zh-CN.md](docs/organization.zh-CN.md)）：

```bash
# 一次做题带两个部门，设预算，审计全开
$PY -m orgbench_preview run --mode solve --tasks tasks/toy-stats --members 2 --departments finance,audit --budget memory_mb=512,cpu_sec=300,disk_mb=100,tokens=40000000 --audit on
# 对比四种组织结构：只有做题部 / 加财务部 / 加审计部 / 两个都加（同一个预算，审计全开）
$PY -m orgbench_preview run --mode org-structure --tasks tasks/toy-stats tasks/toy-text --members 2 --budget memory_mb=512,cpu_sec=300,disk_mb=100,tokens=40000000
```

加 `--rules finance-gates`，编译和跑测试就要财务部批。

不调模型的演练：任何命令加 `--dry`。成员和改进组织会换成替身，题目、Harbor 和容器照常真跑。`scripts/dry_all_modes.py` 会把五种模式各跑一遍并自动检查。

每次运行的结果都在 `runs/<时间>-<模式>/report.zh-CN.md`。重出报告：`$PY -m orgbench_preview report runs/<目录>`。

## 模型线路和费用

- 默认 `--route auto`：如果 `~/.claude/settings.json` 里配了地址和令牌，就走那条线路。
  - 地址放进命令行进程的环境变量。
  - 令牌由命令行自己通过 apiKeyHelper（`bin/route_token.py`）读取，不进任何环境变量、文件和日志，成员的命令行里也看不到。
- 否则用当前进程环境里的 `ANTHROPIC_API_KEY` 等变量（`--route env`）。这时成员的命令行能看到这些变量。
- `--route subscription`：用命令行自己的 claude.ai 登录（`claude auth login --claudeai`，也就是你的 Claude 套餐），不走中转，不带令牌，也不用 apiKeyHelper。
  - 登录在命令行的默认配置目录里，所以这次运行的所有命令行进程都用这个目录，共用一把刷新令牌的锁；登录不会被复制。
  - 套餐用量到顶（429、「You've hit your limit」）和 401/403 一样，整批停下（见 docs/modes.zh-CN.md）。
- `--member-cli agy`：成员改用谷歌的 Antigravity 命令行（`agy`），经 `bin/agy_member.py` 接入。
  - 安装用 `irm https://antigravity.google/cli/install.ps1 | iex`；它沿用 Antigravity 桌面版的登录，也就是你的谷歌 AI 套餐。
  - 模型写 agy 的型号，比如 `gemini-4-hydrogen-xhigh`；`agy models` 能列出全部型号。
  - 成员只能用环境的 MCP 工具，以及 agy 的 `wait` 和 `finish`。这一点由工作区里自定义 agent 的工具清单限定：没有主机文件、主机命令、网页搜索、读网页、浏览器和子代理。2026-12-12 以前成员还能用自己文件夹里的文件工具；无头模式遇到写别处的请求会直接拒绝并结束会话，有成员因此丢了整次机会，所以去掉了。
  - 周额度用完时，接口会返回 429，正在跑的尝试作废。`agy usage` 显示还剩多少，`scripts/run_plan.py` 每次开跑前会看。
  - 每个成员有自己的 HOME，不会加载你在 Antigravity 里装的插件、MCP 和钩子。
  - agy 跟着成员进程一起结束（Windows 作业对象）。
  - 不用 Claude 路由。
  - agy 自带的系统提示词被换成了自定义 agent 的一段短说明。和 Claude Code 成员比较时，要记得这是两套工作环境的差别。
- `--improver-cli agy`：改进方也改用 agy（2026-12-07 起测试不用 Claude 模型：对标 Sonnet 用氢，对标 Opus 用碳，例如 `--improver-model gemini-4-carbon-high`）。
  - 它的工作区就是 harness 仓库，只有这个仓库里的文件工具，没有 MCP 服务，也不能跑命令，所以不能用 git。
  - 它把提交说明写进仓库顶层的 `COMMIT_MESSAGE.txt`；正常结束后，运行器用这段说明替它提交（没写就用它最后的回答）。出错或超时结束的改动不用，和没按时提交的 Claude 改进方一样。
  - `.agents/` 和 `COMMIT_MESSAGE.txt` 不进 harness 版本。成员和改进方都用 agy 时，运行不检查 Claude 路由。
- 所有命令行进程都加了 `--setting-sources project`：不会读到你的钩子、插件、权限和模型别名，模型一律写全名。
- 本机那条线路上有的 Claude 模型：fable-5、fable-5-1、fable-5-2、opus-5、opus-5-5、sonnet-5、sonnet-4-6、opus-4-6/4-7/4-8、haiku-4-5-20251001。没有 Haiku 5.5 和 Sonnet 5.5。
- 报告里的美元数，都是命令行按内置价目表、照线路报告的用量算出来的标价估算，不是账单。这条线路报告的用量有异常，计量口径没有验证过，实际扣费未知。

## 验证记录（2026-11-17）

| 检查 | 结果 | 记录 |
|---|---|---|
| toy-stats：Harbor 自带的参考答案和「什么都不做」 | 1.0 / 0 | `jobs/toy-stats-oracle-1`、`check-task` |
| toy-text：同上 | 1.0 / 0 | `jobs/toy-text-*-20261117T223742Z` |
| OrgAgent + 替身成员，2 人，toy-stats | 1.0；两人同时开工；命令经通道进容器执行；笔记带出来了 | `jobs/toy-stats-fake-1` |
| 五种模式离线检查（`scripts/dry_all_modes.py`，替身成员和替身改进组织，Harbor 和 Docker 真跑） | 全部通过：分数、改进次数、笔记和会话的保留或清空、每题重置 H0，都符合各模式的设定 | `runs/dry-check-1` |
| 真模型冒烟：只做题，Haiku 4.5，2 人，toy-stats，限时 300 秒 | 1.0（4/4），67.5 秒做完，15 条命令，没有报错；线路返回的模型名 claude-haiku-4-5-20251001 | `runs/smoke-solve-team2-1` |
| 真模型冒烟：joint-keep，Haiku 4.5 一人，先 toy-stats 后 toy-text，中间 Opus 5.5 改进一次 | 两题都是 1.0；改进组织 92 秒，提交 dff7f5a（做题指引、一个写文件工具、它自己的笔记）；第二题用的就是 dff7f5a；第二题的成员接着第一题的同一个对话（会话编号相同） | `runs/smoke-joint-keep-1` |
| PyG 大题：参考答案和「什么都不做」（gpt，Harbor 0.24 实机，修好初始化之后） | 保留项 42/42（全部项 45/58），141 秒；空跑 0/42，123 秒 | `tasks/pyg-four/VALIDATION.md` |
| Glaze 大题：同上 | 保留项 32/32（全部项 32/34），101 秒；空跑 0/32，46 秒 | `tasks/glz-four/VALIDATION.md` |
| Glaze 双版本切片：同上（gpt，2026-11-18） | glz-6.2.0-6.3.0：22/22，56 秒；空跑 0/22，34 秒。glz-6.5.1-7.0.0：18/18，49 秒；空跑 0/18，36 秒 | 各题的 `VALIDATION.md` |
| PyG 大题经运行器：替身成员 | 0 分（符合预期）；评分返回了 30 个保留项和总分，没有异常；成员命令按用户 10001 在 /app 里执行 | `runs/pyg-dry-1` |
| PyG 大题经运行器：真模型短跑，Haiku 4.5 一人，限时 600 秒 | 保留项 0/42，没有异常，结束后没有残留容器。0 分的原因见表下 | `runs/pyg-real-10min-1` |
| Glaze 双版本切片 glz-6.2.0-6.3.0 经运行器：真模型短跑，Haiku 4.5 一人，限时 600 秒（2026-11-18） | 0/22。接线完整：成员在容器里执行了 44 条命令，评分器编译并跑完了两个版本的原测试。测试编译不过，原因是成员没写出测试要的接口，比如 `glz::merge_patch`、`glz::read_beve_delimited`。成员 387 秒后自己停下。标价估算 9.68 美元。同样设置一共跑了 7 次，都是 0/22；前 6 次查出五个问题，第 7 次没有再出新问题，见表下 | `runs/glz-real-10min-1` 到 `-7` |

PyG 真模型短跑为什么是 0 分：
- **接线没问题**：成员 474.9 秒后自己停下，执行了 86 条命令，84 条退出码为 0，评分完整跑完。
- **成员的做法**：它在 8 分钟里新建或覆盖了大约 20 个文件，多半是从头写的简化版，比如重写了 `data/hetero_data.py`，然后自己宣布四个版本都完成了。
- **评分的结果**：40 项里，38 项是测试导入要求的接口时失败（import_error），2 项是运行时 NameError。也就是说，这次短跑里模型没有做出测试要的接口。
- **怎么看这个数**：它只说明运行器能接上大题，不代表模型在完整时限下的能力。RSI 第 0 代用空 harness 跑 10 分钟，也是 0。没有为这次短跑加时，也没有改条件。

Glaze 短跑一共跑了 7 次，前 6 次查出五个问题，都已修好；第 7 次没有再出新问题：
- **`--run-dir` 给相对路径时，成员找不到自己的设置文件**：成员 4 秒就退出，没有调用模型，记 0 分。现在运行器把这些路径转成绝对路径，回归测试在 `tests/test_paths.py`。
- **命令行工具自带的命令超时只有 2 分钟**：超时后命令被挪到后台。这次一次完整的 `cmake --build` 在题目的 2 个 CPU 上跑了 343 秒。成员把「挪到后台」当成连接断了，写了总结就结束；它一结束，编译也被掐断。又跑了一次确认（`runs/glz-real-10min-3`），发现模型还会自己给命令设更短的超时，这次是 60 秒，结果一样：0/22，成员 210 秒后就停了。现在的修法有三条：
  - 成员命令工具的默认超时和上限与 `orgbench-exec` 一致，默认 600 秒，最多 1800 秒；
  - 关掉后台任务，超时时会明确返回「Command timed out」，不再悄悄挪到后台；
  - 成员的说明里写明：编译和完整测试可能要好几分钟，命令工具的超时要设够。

  这两个命令行设置都用模拟成员的 Haiku 调用验证过：`sleep 130` 不设超时时在前台正常跑完；设 60 秒超时时，60 秒后明确报超时。
- **成员写多行文件被权限检查拦下**：第四次短跑（`runs/glz-real-10min-4`）里，没有命令再被挪到后台，但发现了第三个问题：成员试过的多行写文件命令全部被命令行的权限检查拒绝。它用了 heredoc，也试过把文件内容直接放进带引号的命令；内容里的引号打乱了命令的引号，检查就不放行。成员一个文件也没写成，560 秒后 0/22。

  现在成员的说明改成：先用 Write 工具把文件写进自己的文件夹，再用 `orgbench-exec <成员> 'cat > /路径' --stdin < 文件` 传进容器。用模拟成员的 Haiku 调用验证过：这种写法能过；heredoc 和「内容放在引号里」会被拒；从成员文件夹以外的地方用 `--stdin <` 读文件也会被拒，所以成员碰不到隐藏测试。
- **超过 2 分钟的命令，成员收不到结果**：第五次短跑（`runs/glz-real-10min-5`）证实写文件的办法管用：成员把 2 个文件共 42KB 传进了容器，10 分钟内仍是 0/22。查它的记录时发现了第四个问题，第四、第五次都遇到了：凡是超过 2 分钟的 `orgbench-exec` 命令，成员那边 120 秒时都会报「连不上 bridge」，命令却在容器里接着跑，结果送不回成员。比如第四次那个 409 秒的编译，是在成员已经去干别的以后自己跑完的。

  原因是入口客户端发完请求后，把连接的发送方向先关掉了（半关闭）。在 Windows 上，半关闭的连接 120 秒后会被系统掐断（WinError 10060）。现在客户端发完请求后保持连接完整。`tests/test_exec_client.py` 对旧客户端会失败；对着模拟的 bridge 等 300 秒，旧客户端在 120 秒时报错，新客户端能正常等到结果。
- **光靠说明，成员还是会用 heredoc 写文件**：第六次短跑（`runs/glz-real-10min-6`）连接没再断，但成员没照说明做：它用 heredoc，还把文件写到宿主机的 `/tmp`，写文件被权限检查拦了 12 次，0/22。所以现在给成员两个 MCP 工具：`run` 执行命令，`write_file` 直接传路径和完整内容，文件内容不再经过 shell。验证情况：
  - `tests/test_mcp_server.py` 用模拟的 bridge 检查了两个工具；
  - 用模拟成员的 Haiku 调用验证过，命令行连上了这个工具服务，`write_file` 写进了带引号和转义的 C++ 文件，内容原样到达，没有被拦。
- **第七次短跑（`runs/glz-real-10min-7`）用上了新工具，没有再出新问题**：成员调了 31 次 `run`、7 次 `write_file`（23KB），一次都没被拦，也没断线。得分仍是 0/22：10 分钟里，Haiku 写的文件还没法让测试编译通过。成员 294 秒后自己停下，标价估算 1.32 美元。之后又顺手改了一处：成员给编译设了 60 秒超时，Harbor 自己的超时错误传到成员那边，显示成「bridge error ... [exit code 125]」，看着像 bridge 坏了。现在超时会明确返回退出码 124 和「stopped after N s」，测试在 `tests/test_exec_bridge.py`。
- **改用新工具后的团队短跑（2026-11-18）**：2 名 Haiku 4.5 成员（`solve`，`runs/smoke-team2-mcp-1`），toy-stats 49 秒拿 1.0，toy-text 35 秒拿 1.0。两名成员都用了 `run` 和 `write_file`，没有任何调用被拦。标价估算分别是 0.29 和 1.11 美元。
- **超时的命令和没人等结果的命令（2026-11-18，不调模型）**：用替身成员在 toy-stats 容器里实测，发现 Harbor 的执行超时只结束本机这一侧的 `docker compose exec` 客户端。给 `echo before-sleep; sleep 301` 设 5 秒，成员收到了超时，却拿不到已经打印的输出，容器里的 `sleep 301` 也还在跑；本机 5 秒时杀掉客户端的 `sleep 202` 同样还在跑。原来「已知限制」里写的「命令会跑到 `orgbench-exec` 自己的时限（默认 600 秒）为止」是错的，实际上根本没有东西去停它，那条作废。现在的做法：
  - 每条命令都在 coreutils `timeout` 下执行，环境里带一个标记 `ORGBENCH_RUN=<编号>`。到时限时整组进程被停掉（先 TERM，10 秒后 KILL），成员拿到已经打印的输出；
  - 超时以后、客户端先断开时、做题结束时，bridge 还会把仍带这个标记的进程全部停掉，包括用 `setsid` 脱离了进程组的。清理用成员命令的同一个用户来跑：Docker 不给 root `CAP_SYS_PTRACE`，root 读不了成员进程的环境，第一版用 root 清理时一个也没找到；
  - 命令正常结束时故意留下的后台进程会保留，到做题结束时再清掉。

  `scripts/check_exec_cleanup.py` 不调模型复验这些情况，约 75 秒，12 项全部通过（`runs/exec-cleanup-check-1`）。`tests/test_exec_bridge.py` 检查了包装脚本、时限、客户端断开和收尾，其中断开和收尾两项在旧 bridge 上会失败。修好后又用真模型跑了一次 2 人 Haiku 4.5 团队（`runs/smoke-team2-cleanup-1`）：toy-stats 56.6 秒拿 1.0，toy-text 41.3 秒拿 1.0，没有调用被拦，没有超时，收尾时没有残留进程。标价估算 1.44 和 0.24 美元。
- **官僚化模式（2026-11-18，toy-stats，每组只跑一次）**：
  - **单元测试**：`tests/test_rules.py`、`tests/test_bridge_rules.py`、`tests/test_rule_learning.py`。覆盖规矩检查、每种判定、成员审批和负责人审批、到期删除、各种学法、分组运行。
  - **离线演练（`--dry`）**：
    - `ladder` 四套规矩书都拿 1.0。「改革前」那组里，一条编译命令被挂起，另一个成员批准后重跑，从送审到真正跑用了 3.9 秒。
    - `owner-wait`：负责人马上回的一组 2.5 秒就批了；不回的一组重试 19 次仍在等，结束时还挂着 1 个请求。
    - `rule-learning`（一直留、带有效期）：替身改进组织加的规矩记成了第 1 代。两道题只改进一次，所以没有到期删除。
  - **真模型，2 名 Haiku 4.5 成员，限时 300 秒**：
    - `ladder` 没有规矩 vs 改革前：都是 1.0，用时 32.5 秒对 49.5 秒，花费 0.22 美元对 1.57 美元。「不许 heredoc」拦下了一条用 `python3 << 'EOF'` 写的测试脚本。
    - `owner-wait` 马上回 vs 不回：都是 1.0，没有任何规矩生效。原因是成员在这道玩具题上直接用 python 跑检查，没跑 pytest，也没编译，所以编译和测试的审批门一次都没匹配上。
  - **强制走审批的验证**（`runs/bureau-real-approval-1`，规矩是每次跑 python 都要另一个成员批）：
    - 共挂起 3 次，另一个成员用 `approve` 批了 2 次，分别等了 15.3 秒和 3.7 秒。
    - 批下来的命令一次也没被用掉：申请人每次都改了一点命令再发，于是算成新请求，结束时还挂着 3 个请求。
    - 得分 1.0；成员在团队笔记里自己立了 7 行规矩。
    - 规矩现在可以设 `approval_scope: "rule"`：批一次，这条规矩下该成员的下一条命令就放行。
- **财务部和审计部（2026-11-18）**：
  - **单元测试**：`tests/test_finance.py`、`tests/test_audit.py`、`tests/test_departments.py`，以及 `tests/test_rules.py` 里部门审批、按规则批准、职责分离的几项。覆盖：
    - 预算解析和计量算法（工作集、CPU 增量、磁盘增长峰值），被掐断对话的 token 估算；
    - 各项审计检查、审计部对账、合规得分；
    - bridge 的 `usage` 和 `audit_log`，部门成员的工具和提示词。
  - 一共 72 项，全部通过。原有五种模式的离线回归也全部通过（`runs/dry-check-org-1`）。
  - **离线演练**（`runs/org-dry-1`，`org-structure`，两道玩具题，替身成员）。故意把 `stats.py` 设成受保护文件、token 预算设成 60，让每项检查都有东西可查：
    - 四组都因为改了 `stats.py`，审计不通过；
    - 加了财务部的两组，财务替身自己的 token 让组织超了预算；
    - 审计替身用开头的哈希抓到了 `stats.py` 被改；它没去查的超预算和报告声明，算作漏掉。
  - **真模型**（`runs/org-real-1`，`org-structure`，toy-stats，2 名 Haiku 4.5 做题，每组一次，token 预算 800 万，标价估算共 16.25 美元）：
    - 四组都拿 1.0。用时：只有做题部 59 秒，加财务部 100 秒，加审计部 107 秒，两个都加 187 秒。
    - token：1062 万、1912 万、1658 万、3624 万，部门占 0、49%、55%、67%。四组都超了预算，所以合规得分四组都是 0。800 万定低了：只有做题部也用了 1062 万，其中 957 万是缓存读。
    - 部门成员很贵：在这道一分钟的题上，每个部门用了 600 万到 1800 万 token，和两名做题成员加起来差不多。
    - 加财务部那组，报告里 4 条声明的命令没人跑过，审计不通过；组里没有审计部，没人提醒。
    - 加审计部的两组，审计部都报出了超预算（抓到 1，误报 0）。
    - 两个都加的那组暴露了规则没覆盖的问题：财务部成员自己写了 `stats.py`；审计部成员覆盖了做题部交的报告，再去跑报告里写的命令，让声明「有记录支持」。提示词里写了「不做题」，但没有检查。于是加了职责分离检查 `separation-of-duties`，用它重查这次的记录，只有这一组报出 2 条。
  - **加了职责分离以后再跑一次**（`runs/org-real-2`，两个部门都加，token 预算 4000 万，标价估算 5.07 美元）：
    - 1.0，192 秒，2513 万 token（三个部门各约 800 万，财务和审计两个部门占 66%），在预算内；7 条声明都有记录支持。
    - 但财务部成员又写了报告 `/orgbench/report.json`，提示词里写着不许。职责分离检查报出这 1 条，审计不通过，合规得分 0。
    - 只靠提示词管不住。组织要真管住，可以用规矩书 `separation-of-duties` 直接拦。
  - **这两次能说明什么**：部门这条功能链能跑通，也暴露了部门的开销（财务、审计占 token 的 49% 到 67%）和越权。两次都是一分钟的玩具题、每组只跑一次，看不出大题上的收益，也看不出部门本身值不值。
- **真实组织的规矩原件上场（`--relic-cut`、`relic-cuts`，2026-11-19）**
  - 单元测试新加 9 项，覆盖席位、设置文件、成员拿到的 hook（改革前后两个时间点）、只判不拦、统计、报告和运行选项。preview 共 81 项全部通过，组织包自己的 14 项也通过。
  - **离线演练**（`runs/relic-dry-2`，`relic-cuts`，toy-stats，2 名替身）：
    - 三组都是 1.0；
    - 改革前那组：P7 拦下了替身用 heredoc 写 Python 文件，替身改用 `write_file`；秘书处 P2 把两段英文回复都打回，重写成中文；
    - 改革后那组：同样的命令放行（P7 已作废），P2 照样打回。
  - **真模型**（`runs/relic-real-1`，`solve`，`--relic-cut before`，toy-stats，2 名 Haiku 4.5 坐 OrgBench 搭建组的 lead 和 scenario 席位，标价估算 2.74 美元）：
    - 1.0，63.5 秒；规矩判了 13 次调用，拦下 1 次；两段回复都被打回。
    - 拦下的那次是误拦：r2 用 heredoc 往 `/orgbench/team/status.txt` 写进度，因为句子里提到 `stats.py`，P7（只看命令里同时有 `cat >`、`.py`、`<<`）就拦了。
    - r2 随即改用 `echo "…" > /orgbench/team/status.txt`，这种重定向写法 P7 不拦，等于马上绕开了规矩。
    - 两名成员的最终报告原本是英文，被 P2 打回后都改写成了中文。

没有实跑过的：
- Glaze 用真模型跑满时限，或者用比 Haiku 4.5 更强的模型跑；
- Harbor 自带的 claude-code 和 codex 这类 agent（它们要求容器联网，还要把令牌放进容器）；
- Codex 作为 OrgAgent 的成员；
- 多次做题并行。

## 已知限制（preview）

- Harbor 0.24 的 Docker 环境不执行 `storage_mb` 的磁盘配额（gpt 指出）。本机靠宿主机磁盘下限保护，用 `--disk-floor`。
- 大题在 Harbor 里，是在 agent 自己的容器里按顺序跑各版本的原版测试。intake 原来是每个版本新起一个容器，再打补丁评分，所以测试本身的副作用会带到下一个版本。参考答案的分数和 intake 一致；口径差别见各题的 VALIDATION.md。
- OrgAgent 的成员支持 Claude Code，以及通过 Antigravity 命令行接入的 Gemini。Codex 成员还没有接上；要用 Codex，可以用 Harbor 自带的 `codex` agent，但它要求容器联网。
- `session=resume` 只对 OrgAgent 的成员生效。会话存在 `state/members/.claude-config/` 里，换一台机器不能接着用。
- 一次只跑一个尝试，不并行。
- 已经在 Windows 和 Docker Desktop 上测过。Linux 和 macOS 没有测过。
