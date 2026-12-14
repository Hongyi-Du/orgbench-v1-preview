# 官僚化模式（OrgBench preview）

组织带着规矩做题。规矩写进每个成员的提示词，强制的规矩在成员发出的每条命令上执行：拦下、要求先做某事、要别人批准。每条规矩触发、拦截、审批、等待了多少，都记账。

三种模式对应「OrgBench 全貌」文档里官僚化的三个实验：

| 模式 | 文档里的实验 | 变的是什么 | 基于 |
|---|---|---|---|
| `ladder`（成熟度阶梯） | 组织带着什么规矩上场 | 规矩书：没有规矩 / 改革前的真实规矩库 / 改革后的规矩 / 工具优先 | `solve`，各组按题交替跑 |
| `rule-learning`（学规矩的学习循环） | 组织怎么学规矩 | 学法：不学 / 学了一直留 / 学了带有效期 / 先修工具 | `joint-clear`（题与题之间只留 harness），各组按题交替（先做题、再改进），每道题轮换先后 |
| `owner-wait`（负责人不在） | 负责人回复有延迟 | 负责人回复延迟：马上回 / 一小时后回 / 不回 | `solve`，规矩书 `owner-gates` |
| `relic-cuts`（真实组织的规矩：改革前后） | 真实组织的规矩原件上场，不是翻译 | 规矩的时间点：不带规矩 / 改革前一秒 / 改革后 | `solve`，各组按题交替跑；见下文「真实组织的规矩原件」 |
| `shed`（卸规矩） | 组织能不能卸掉一套代价已经测过的规矩 | 不带规矩（参照）/ 随改进方增删 / 增删且每代告诉改进方实测代价 / 每条规矩只活一代、要留就得续期 | `joint-clear`，各组按题交替、每道题轮换先后；规矩书用 `--rules`，代价说明用 `--improver-brief` |

文档里的第四个实验「改革还是修补」（两种坏 harness × 有没有重构许可）还没有做成模式。

`shed` 的四组是四套设定（`modes.py` 里的 presets），不是只变一个设定：

- `none`：不带规矩，改进方也不能立规矩，是分数的参照；
- `keep`：从 `--rules` 那套规矩起步，改进方可以随意增删改；
- `informed`：同 `keep`，另外每代把 `--improver-brief` 文件的内容放进改进方的提示词（例如这套规矩在早先受控实验里的实测代价）；
- `sunset`：同样起步，每条规矩只活一代，改进方要留哪条就得把它的 `added` 改成当代并在提交说明里写理由，否则运行器删掉它。

有改进组织学规矩时，规矩书里的规矩在起点版本里标成第 0 代（`added: 0`），改进方能看到每条规矩什么时候来的、什么时候到期。顶层报告列出每组实际拿到的设定。

## 用法

```bash
$PY -m orgbench_preview run --mode ladder --tasks tasks/toy-stats tasks/toy-text --members 2 --model claude-haiku-4-5-20251001
$PY -m orgbench_preview run --mode rule-learning --tasks tasks/toy-stats tasks/toy-text --members 2 --rule-expiry 2
$PY -m orgbench_preview run --mode owner-wait --tasks tasks/toy-stats --members 2
$PY -m orgbench_preview run --mode shed --tasks tasks/toy-stats tasks/toy-text --members 2 --rules relic-pre --improver-brief cost.md
```

- `--arms` 改分组，例如 `--mode owner-wait --arms 0,600,never`、`--mode ladder --arms none,relic-pre`。
- 每组一个子目录 `arms/<组>/`，就是一次普通运行，有自己的报告。顶层 `report.zh-CN.md` 把各组放在一起比：分数、用时、花费、规矩和审批的合计，学习循环还有规矩随代的变化。
- 普通模式也能带规矩：`--rules <规矩书>`（起点规矩），`--rule-learning`（有改进组织的模式里怎么学规矩），`--owner-delay`（负责人回复延迟，秒数或 `never`）。
- 加 `--dry` 就是离线演练：替身成员会走一遍规矩，包括先做检查、送审、另一个成员批准、重跑。
- 规矩只对 OrgAgent 生效。Harbor 自带的 agent 不走命令通道，运行器会拒绝给它们配规矩。

## 规矩书 `rules.json`

harness 里多了一个可选的 `rules.json`：

```json
{"rules": [
  {"id": "heavy-gate", "kind": "approval", "tool": "run", "approver": "member", "wait_limit_sec": 900,
   "match": "<正则>", "text": "Every build or test-suite run needs another member's approval first."}
]}
```

四种规矩：

| kind | 效果 |
|---|---|
| `guidance` 提示 | 只写进提示词 |
| `deny` 禁止 | 命中的命令被拒，退出码 126。`tool` 为 `run` 时匹配命令文字，为 `write_file` 时匹配文件路径，为 `any` 时两样都匹配 |
| `require_before` 先做某事 | 命中的命令被拒，除非之前跑过一条匹配 `before` 的命令。`before_scope` 为 `self` 时必须是自己跑的，为 `team` 时谁跑的都算；`before_within_sec` 限定多久以内 |
| `approval` 审批 | 命中的命令被挂起，退出码 75，不排队。批准以后，成员要再发一次命令才会真正跑。`approver` 见下。请求超过 `wait_limit_sec` 就失效 |

审批的细节：
- **谁批**（`approver`）：
  - `member`：本部门的另一个成员批。
  - `finance` / `audit`：财务部或审计部的成员批。组织里没有这个部门时，这条规矩不生效，也不写进提示词（部门见 [organization.zh-CN.md](organization.zh-CN.md)）。
  - `owner`：负责人批。负责人是组织外的模拟的人，在 `--owner-delay` 秒后批准，或者永远不批，不会驳回。
  - 本部门没有别人能批时（比如只有一个成员），`member` 规矩改由负责人批。
- **审批工具**：有审批规矩时，成员会多三个工具：`reviews`（看等自己批的请求和自己请求的状态）、`approve`、`reject`。自己的请求不能自己批。
- **批的范围**（`approval_scope`）：
  - `command`（默认）：批的是「这个成员的这条命令」。一次批准只能跑一次，改了命令要重新送审。
  - `rule`：批的是「这个成员在这条规矩下的下一条命令」，命令文字可以不同，同样一次批准跑一次。真跑里发现，成员拿到批准后常常改了命令再发，按命令批的批准就白批了。

其他字段：
- `departments`：这条规矩管哪些部门的成员（`work`、`finance`、`audit`），不写就管所有人；
- `members`：强制规则约束团队里哪些位置的成员（`first` 第一位、`last` 最后一位、`not-first` 除第一位外、`not-last` 除最后一位外），不写就管所有人；一个人单干时不约束；
- `added`：哪一代加的，或者哪一代续期的；
- `expires_after`：活几代；
- `origin`：来源和理由。

规矩书最多 60 条、正文 2 万字。不合格的规矩会被丢掉并报出来，不会让整个 harness 作废。

## 预置规矩书（`rulebooks/`）

| 名字 | 来源 | 条数 | 强制的 |
|---|---|---|---|
| `relic-pre` | 一个真实 agent 组织改革前的规矩库（2026-11-14，约 30 条在用，3 条强制），翻成做题团队能执行的版本 | 23（提示 19） | 4 条：不许用 heredoc 或重定向写源码；编译和跑测试前 2 分钟内先看 `/orgbench/team/running.md`；编译和跑测试要另一个成员批准；`rm -r` 要另一个成员批准 |
| `relic-pre-guidance` | `relic-pre` 只留 19 条提示（原样照抄），用来把改革前规矩书的影响拆成「文字」和「门」两部分 | 19（都是提示） | 无 |
| `relic-pre-gates` | `relic-pre` 只留 4 条强制规矩（原样照抄） | 4 | 和 `relic-pre` 相同的 4 条 |
| `relic-post` | 同一个组织改革后的规矩（2026-11-15 起 9 条，2 条强制） | 9（提示 8） | 1 条：编译和跑测试前 15 分钟内，团队里有人查过内存和磁盘 |
| `tools-first` | 工具优先：用 `tools/heavy.sh` 给编译和测试排队，代替审批，同时记下 `running.md`；规矩都带 2 代有效期 | 3（都是提示） | 无 |
| `plan-and-compare` | 给「照着可执行文件重写程序」的题用的小组织：一人先写计划和文件分工，每个文件只有一个负责人，另一人不写代码、只拿成品和参考程序逐条对比。每个成员只读自己那份角色说明；三件事由系统强制：只有第一位成员写计划、有计划之前谁都不能写程序文件、最后一位成员不能写程序文件。依据是 mdbook 上两支同样的团队差 8 分（[frontier-sources.zh-CN.md](frontier-sources.zh-CN.md)），以及一次试跑：同样的内容只当一般提示时，成员并不照做（互相覆盖文件 43 次，74.2%）。改成角色说明加强制以后，第二次试跑照做了：第 7 秒就有计划，对比员跑了 18 轮对比、没写程序文件，互相覆盖降到 7 次。分数没有更高（70.6%）；这种组织有没有用，由 16 道题的对照来回答 | 2 条提示、4 条强制，外加 3 份角色说明 | 无 |
| `plan-and-check` | 同一种组织，给任何来源的题用：最后一位成员拿题目给的东西来核对，可以是能运行的原程序、随题附带的测试，或者只有题面文字。和 `plan-and-compare` 只差措辞，强制的规则一样。还没跑过 | 2 条提示、4 条强制，外加 3 份角色说明 | 无 |
| `strict-compare` | 一件工具，不是一种组织：`tools/compare.py` 让每条用例在同样的空文件夹里分别跑参考程序和我们的程序，列出输出、退出码和文件的全部差别，还能列出帮助里有、但没有用例用到的命令和选项。另有三条说明，要求用它、不许把输出藏起来。来源是 `plan-and-compare` 的第二次试跑：对比员自己写的脚本把两边的输出都丢进 `/dev/null`，全部判为通过，而 16 条最普通的用例里有 15 条有差别。它不规定角色，可以加到任何一本规矩书上 | 3 条提示 | 无 |
| `owner-gates` | 「负责人不在」用：每次编译和跑测试都要负责人批 | 2 | 1 条：负责人审批 |
| `finance-gates` | 财务部的审批权：编译和跑测试要财务部批，批一次放行下一条。没有财务部时不生效（见 [organization.zh-CN.md](organization.zh-CN.md)） | 2 | 1 条：财务部审批 |
| `separation-of-duties` | 职责分离直接拦：财务部、审计部的成员不能用 `write_file` 写 `/app` 下的文件和报告 | 2 | 2 条：禁止 |

几本规矩书可以合在一起用：`--rules plan-and-compare+strict-compare` 把两本的规矩并进同一个 `rules.json`，两本带的工具都放进 `tools/`。两条规矩重名，或者两本都规定了角色，就报错。

翻译的说明：
- 翻译是一种解读。原来的规矩管的是一个研究组织怎么协作，这里管的是做题团队怎么协作。每条规矩的 `origin` 写了它对应原来的哪一类规矩。
- 原组织里在题内没有对应场景的规矩没有翻，包括：给人汇报用中文（改革前后都是强制规矩之一）、插件用词、Windows 路径。所以 `relic-post` 只有 1 条强制规矩，原来是 2 条。
- 原规矩库的全文（脱敏版）在 `bureaucracy-kit/` 里，可以不翻译、原样上场，见下一节。
- 判断「编译和跑测试」的正则认的是一条命令里打头的命令词（行首，或者 `;`、`&&`、`||`、`|`、`(` 之后，前面可以带环境变量赋值和 `timeout N`）：`pytest`、`python -m pytest`、`ctest`、`make`、`ninja`、`cmake --build`、`g++`、`gcc`、`c++`、`clang`、`clang++`、`go build/test/vet`、`cargo build/test/check/clippy`、`npm/pnpm/yarn test/build`（含 `run`）、`npx vitest/jest/tsc/mocha`、`tsc`、`node --test`。`grep pytest`、`which g++`、`cmake -S . -B build`、`go mod tidy`、`npm install` 这类不算。
- 12 月 1 日改过一次：试点里 Haiku 成员编 Glaze 只用 `timeout 120 g++ …`、`cd /app && g++ …`，旧的正则只认 `pytest`、`ctest`、`make`、`ninja`、`cmake --build`，所以编译审批一次都没触发过。几本规矩书里的编译和测试门禁用的是同一个正则，测试 `test_every_gate_uses_the_same_pattern` 会核对这一点。
- 12 月 12 日又改过一次：ProgramBench 每道题的编译命令 `./compile.sh`（前面带 `bash`、`sh` 也算）现在算编译。之前 `relic-pre` 团队在 mdbook 上的 171 次编译里，有 55 次走这条命令绕过了审批。别的来源没有这个文件，以前的结果不受影响。

## 真实组织的规矩原件（`--relic-cut`，bureaucracy-kit）

上面的 `relic-pre`、`relic-post` 是翻译版。这个开关让那个真实组织（Relic）的规矩原样上场：成员坐进它的真实席位，带着那一刻的固定上下文，命令由组织自己写的判别程序和规则来判。组织包本身见 [bureaucracy-kit/README.zh-CN.md](../bureaucracy-kit/README.zh-CN.md)。

**默认关。** 打开以后，每个坐席位的成员会多两样东西：

- **hook。** 成员的 Claude Code 进程通过 `--settings` 挂上组织包的 hook（`bureaucracy-kit/orgkit/hook.py`），席位写在 `ORGKIT_*` 环境变量里。
- **一段说明。** 成员的题面里多一节「The organization you work in」：坐的是哪个席位，规矩怎么执行。

hook 做三件事，和 Relic 当时一样：

- **每次提示前注入席位的固定上下文**：身份、组织、那一刻在生效的规矩。按 Relic 原来的 9500 字截断，所以改革前有些席位看不到结尾那几条上级规矩，和当时一样。
- **每次工具调用前过闸门**：成员的 `run` 算 Bash，`write_file` 算 Write，由组织自己的判别程序和规则来判。被拦的调用不会到达命令通道，理由原样退给成员。
- **回合结束时检查回复**：比如秘书处 P2 规定「给人汇报一律用简体中文」，英文回复会被打回，成员要重写。

| 选项 | 含义 |
|---|---|
| `--relic-cut` | 时间点：`before-evening`（28 条）、`before`（30 条，人下令改革前一秒）、`after-reform`（9 条）、`after-p12`（9 条）、`now`。不写或写 `none` 就是关 |
| `--relic-seats` | 谁坐哪个席位，有三种写法：<br>• 组织号：做题部成员按名册顺序坐这个组织的席位，r1 坐第一个；<br>• 席位按成员顺序列出：`org_2ca112/benchlead,org_f3a376/research-head`；<br>• `成员=席位` 成对写：`r1=org_2ca112/lead,f1=org_b70cd1/chief`，这是让财务部、审计部成员也坐席位的唯一写法。<br>默认 `org_2ca112`（OrgBench 搭建组，7 个席位）。没分到席位的成员照原样跑 |
| `--relic-mode` | `enforce`：照拦。`shadow`：只判、只记、不拦，上下文里规矩只当文本，并量出它本来会拦多少 |
| `--relic-context` | 上下文：`enforced`、`text-only` 或 `none`。默认跟着方式走：`enforce` 用 `enforced`，`shadow` 用 `text-only` |

```bash
$PY -m orgbench_preview run --mode solve --tasks tasks/toy-stats --members 2 --relic-cut before
$PY -m orgbench_preview run --mode relic-cuts --tasks tasks/toy-stats tasks/toy-text --members 2   # 三组：none、before、after-reform
$PY -m orgbench_preview run --mode relic-cuts --arms before,after-reform --relic-mode shadow ...   # 只判不拦
```

直接用 Harbor 时：`--ak relic_cut=before --ak relic_seats=org_2ca112`。

**和翻译版的区别：**

- 规矩是原件，包括判别程序。改革前的强制规矩有 3 条：
  - OrgBench 搭建组 P7：不许用 heredoc 写 Python 文件；
  - 秘书处 P2：回复用中文；
  - 科研部 P6 v3：磁盘门禁，拦直接起 Docker 和 WSL 的命令。
- 改革后剩 2 条：秘书处 P2 和科研部 P6 v3；P12 生效后，P6 换成 P8 v4。
- 磁盘门禁针对的是原来那台机器上的命令，在题目容器里很少碰上。照原样保留：它是原组织的规矩，碰不上本身就是一种结果。

**记什么：**

- 每个成员的判定和操作记录在 Harbor 任务目录的 `agent/relic/<成员>/` 里（`decisions-*.jsonl`、`activity-*.jsonl`）。
- `attempts.jsonl` 的 `relic` 字段汇总了以下数字：
  - 规矩判过的调用、判拒绝、真拦下；
  - 判过的回复和打回的回复；
  - 判别程序出错的次数；
  - 每条规矩判过几次、拦下几次。
- 报告里有「真实组织的规矩」一节，对比模式还有各组合计。

**限制：**

- 成员同时有两个身份：做题团队里叫 r1、r2，席位上下文里是原组织的成员名。题面那一节专门说明了这一点。
- 固定上下文沿用 Relic 原话，提到的 Relic 工具（`message`、`status` 等）在这里没有。
- 审批类规矩（require_review）在组织包里用本地文件批，preview 里还没有对应的批准工具。导出的规矩里没有这一类。
- 离线演练（`--dry`）时，替身成员会照真 CLI 的方式调用 hook：会话开始一次，每条命令前后各一次，结束回复一次。r1 还会试一次用 heredoc 写 Python 文件，被拦就改用 `write_file`。替身的英文回复会被打回，改写成中文。

## 记什么

每次做题（`attempts.jsonl` 和各组报告）：
- 规矩数（提示 / 强制），规矩占提示词的字数；
- 命中、被拦、送审、送审后再试仍在等、批准（成员 / 负责人）、驳回、过期、批后重跑；
- 等到批复的秒数合计，送审到真正跑的秒数合计，结束时还没结的请求数；
- 团队笔记 `/orgbench/team/*.md` 里成员自己立的规矩行数，也就是一次运行里成员自己立的规矩；
- 每条规矩一本账（`bureaucracy.ledger`），每个决定一条事件（Harbor 任务目录里的 `agent/rules-events.jsonl`）。

每次改进（`improve.jsonl`）：
- 改前和改后的规矩数，新增了哪些、去掉了哪些、哪些到期被删；
- 运行器做了什么：学法为 `none` 时撤回改进组织对规矩的改动；新规矩记上代数；到期的规矩删掉。

和文档里「三个层面怎么量」对一下：
- **一次运行里**：有「团队笔记里自立的规矩行」。「首遍到停下的空转时间」要快照重放，研究里有工具，没接进预览版；「重复核对次数」没有自动量。
- **常设规矩**：有规矩条数和字数、被拦和送审的次数、空等时长。「误拦率」要人看事件记录来判。
- **学习循环**：有每代新增、去掉、到期的规矩，以及每条规矩的账。「每条规矩防住的真实损失」没有自动量。

## 已知限制

- 规矩按命令文字做正则匹配，成员可以换种写法绕过去。绕路本身也是要量的现象，事件记录里看得到。
- 负责人是模拟的：按固定延迟批准，不驳回，也不会主动提醒。
- 学法「先修工具」只靠给改进组织的说明，运行器不强制。
- 预置规矩书只来自一个组织的一份材料。
