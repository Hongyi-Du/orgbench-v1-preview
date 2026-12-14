# 运行模式（OrgBench preview v0.1）

## 两个场景

- **做题场景（solve）**：一个组织在题目上写代码，按题目原来的评分打分。组织可以是单人，也可以是团队。用什么 agent、几个人、什么做题方法，都在运行配置里写。
- **自我迭代场景（improve）**：一个「改进组织」读做题结果，修改做题方的 harness，再交给做题场景去测。harness 是一个 git 版本库，里面有四样东西：
  - `member.md`：做题方法；
  - `pipeline.json`：流程开关，包括人数、分工、续跑次数和续跑提示、最多轮数；
  - `tools/`：给做题方用的小工具；
  - `NOTES.md`：改进组织自己的笔记。

## 五个状态开关：每样东西在两次做题之间留不留

| 开关 | 管的是什么 | 取值 |
|---|---|---|
| `session` 会话 | 每个做题成员的对话本身 | `new`：每次开新对话；`resume`：下一次接着上一次的对话 |
| `notes` 做题方笔记 | 容器里的 `/orgbench/memory/`。运行器在做题前放进去，做完取出来 | `clear`：每次清空，题面里也不提；`keep`：一直带着，题面告诉成员要读要写 |
| `workspace` 做题环境里的代码 | 工作目录（一般是 `/app`）里的代码 | `fresh`：每次从题目官方起点开始；`carry`：同一道题的下一次做题接着上一次的代码。换了题，一律从那道题的官方起点开始 |
| `harness` harness 版本 | 做题方拿到的 `member.md`、`pipeline.json` 和 `tools/` | `fixed`：固定；`evolve`：跨题保留，边跑边改；`reset-per-task`：每道题都从 H0 开始 |
| `improver_memory` 改进方记忆 | 改进组织的 `NOTES.md` 和它的对话 | `none`：没有改进组织；`keep`：一直保留；`clear`：每次改之前清空；`clear-per-task`：同一道题内保留，换题清空 |

## 五种模式：就是这五个开关的预设

| 模式 | 场景 | session | notes | workspace | harness | improver_memory | 什么时候改 harness |
|---|---|---|---|---|---|---|---|
| `solve` | 只做题 | new | clear | fresh | fixed | none | 不改 |
| `improve` | 只迭代 | new | clear | fresh | evolve | keep | 每代把训练集做完之后 |
| `joint-keep`（持续跑，不清空记忆） | 两个场景一起，按题目顺序跑 | resume | keep | fresh | evolve | keep | 每次做题之后 |
| `joint-clear`（持续跑，清空记忆） | 两个场景一起 | new | clear | fresh | evolve | clear | 每次做题之后 |
| `joint-reset`（每题全部初始化） | 两个场景一起 | new | clear | fresh | reset-per-task | clear-per-task | 同一道题里每次做题之后 |

每个开关都可以在命令行单独改，例如 `--workspace carry`、`--session resume`。

`workspace=carry` 带走的是评分之前的代码：OrgAgent 在成员停下之后、Harbor 开始评分之前，把工作目录打成包。评分脚本会往工作目录里放东西（比如 Glaze 6.5.1 的原版 test.sh 会把隐藏测试拷进 `/app/tests/benchmark_test`），但这些不会进到带走的包里。不能直接拿评分之后的 `/app` 来带。

- **默认不做最后一次改进**：最后一次做题之后不再改 harness，因为改出来的版本后面没有题可测。要改就加 `--improve-last`，报告会把那一版标成「未测」。
- **其他 agent**：Harbor 自带的 agent（claude-code、codex、terminus-2 等）也能用。harness 的 `member.md` 会加在题面前面传给它们。但 session、notes、workspace 这三个开关和流程开关只对 OrgAgent 生效；对其他 agent 不生效，运行时报告里会写明。

几种模式分别回答什么问题：

- **`solve`**：一个固定的 agent 配置能拿多少分。可以用来比较不同 agent，或者比较单人和团队。
- **`improve`**：改进组织能不能在固定训练集上把分数改上去。加 `--holdout` 的话，会用另一组题评估开头那版和最后那版 harness，看改动能不能迁移到别的题。
- **`joint-keep`**：一个系统在一串题上一直跑，改进组织和做题方都在积累。这是最接近「组织在长期工作中学习」的设置。
- **`joint-clear`**：和 `joint-keep` 一样，只是题与题之间留下来的只有 harness。两者一比，就知道会话和笔记本身带来多少。
- **`joint-reset`**：每道题都是一次独立的小规模自我迭代，题与题之间什么都不留。它是两种持续模式的对照：持续模式比它多出来的部分，就是跨题学习的效果。

## 官僚化模式

另有三种模式。每种把上面某个模式跑几组，各组只差一个和常设规矩有关的设定：

- `ladder`：组织带哪套规矩书上场，基于 `solve`；
- `rule-learning`：改进组织怎么学规矩，基于 `joint-clear`；
- `owner-wait`：负责人批审批请求有多慢，基于 `solve`。

harness 里多了一个可选的 `rules.json`。规矩写进成员的提示词，并在成员的命令上执行；每条规矩拦了多少、批了多少、让人等了多久，都记账。详见 [bureaucracy.zh-CN.md](bureaucracy.zh-CN.md)。

## 组织结构模式

`org-structure` 基于 `solve` 跑四组：只有做题部、加财务部、加审计部、两个都加。各组同一个预算（必须给 `--budget`），审计全开。任何模式也都能用 `--departments`、`--budget`、`--audit` 单独开部门、预算和审计。详见 [organization.zh-CN.md](organization.zh-CN.md)。

## 谁负责说做完了（done-owner）和代码快照

`done-owner` 基于 `solve` 跑两组：没有、和有一个负责说「做完了」的成员（`--done-owner first` 或 r1..）。负责人写 `/orgbench/team/DONE.txt`（一行：做完了什么、怎么查的），agent 15 秒内看到后马上停掉所有成员，不再耗到时限。其他成员会被告知谁负责，不要自己写这个文件；agent 记下是谁写的。只有一个成员时，这段话就是单人的停止规则。任何模式都可以用 `--done-owner` 打开。负责人被告知要留到写完这个文件为止；如果它没写文件就结束了这一轮、而队友还在干，agent 会接着它的会话再问一次，按它的启动算，最多每 `owner_recheck_sec`（300 秒）问一次。其他成员被告知：自己那部分做完后留着待命，每隔几分钟用 `sleep 300` 看一次团队笔记，不要在紧循环里轮询这个文件（2026-11-27 有个成员做完自己那部分后，每 3 秒查一次 DONE.txt，查了 105 分钟，缓存读取约 109 美元，而负责人早已没写就走了）。

成员的 CLI 在时限前出错退出（结果里报错、退出码非零、或者根本没打出结果），会被重新启动，最多 `--error-relaunches` 次（默认 5）：如果是上下文到顶那类结束（`blocking_limit`、`prompt_too_long`），开新会话，重新生成第一条提示，并告诉它之前的工作在工作目录和团队笔记里；其他错误就接着原会话。每次启动怎么结束、每次重启的原因，记在 trial 的 `orgagent.json`（member_records）和运行记录（`relaunches`）里。如果是路由回了服务端错误（HTTP 5xx，比如 `API Error: 503` 或 529，见 `members.route_error`）而结束，不算进 `--error-relaunches`：agent 等 60 秒再接着原会话续，可以一直续到时限，次数记在该成员记录的 `route_relaunches` 里。2026-11-27 用户设置里那条路由出了 503 故障（「上游服务暂时不可用」），成员每次启动都在 CLI 里重试约 190 秒后结束，16 分钟内就把所有人的重启次数用光了。故障期间丢掉的时间照样丢了：路由重启次数多的尝试，不能和没有故障的尝试直接比。

如果路由直接拒绝请求（HTTP 401 或 403，鉴权失败或账户付不起，见 `members.route_refused`），整次尝试就停：所有成员都停下，谁也不再重启，agent 在摘要里记 `route_refused`（哪个成员、什么时间、报错原文）。运行器照原样保存这次尝试：Harbor 仍会给留下的代码评分，但这个分数作废，不能当成绩用。之后不再开任何尝试或组，在运行目录写 `stopped.json` 和报告，命令以退出码 3 结束。2026-11-27 从 12:49Z 起，用户设置里那条路由回 `API Error: 403 预扣费额度失败, 当前可支配额度: ＄2.540770`，意思是路由账户余额不够一次请求的预扣。CLI 每次启动重试十次，每个成员把出错重启次数都用光了，接着下一组又照样空耗了 25 分钟。账户没人处理之前，重试没有用。套餐用量到顶（`API Error: 429`、「You've hit your limit」、「usage limit reached」，出现在 `--route subscription` 上，或是 agy 成员报额度错误）也一样整批停下：额度重置之前重启没用，被它打断的尝试作废。

`--keep-going`：成员在时限前正常结束这一轮时，接着它的会话再启动，告诉它这次还在继续，要对照题目说明和题目里的测试检查、修、接着做；可以一次次续，但最多每分钟一次，直到剩余不到 180 秒，或者（带 `--done-owner` 时）DONE.txt 已写。负责说做完了的成员（以及带停止规则的单人）续跑时拿到的是另一段话：DONE.txt 还没写；做完并查过了就现在写，没做完就接着修、接着做。干活成员那段话里有「不要当成已经做完」，给负责人用就等于拿走了它叫停的权力。它属于运行设置，不属于 harness，改进组织改不了它；对干活的成员它取代 harness 自己的续跑。不开它时，print 模式下的 Claude Code 成员觉得做完了就结束：2026-11-27 两批 done-owner 实验里，所有成员都在 2 小时（团队）或 8 小时（单人）的时限里第 5 到 30 分钟就结束，自称完成，实际只拿 0 到 14 分（满分 42），负责人也从没写过 DONE.txt，所以「到顶之后还在干」和「由负责人叫停」都测不到。开了它，没有负责人的那组会一直干到时限，和合并题实验里成员的做法一样；有负责人的那组只能靠负责人写 DONE.txt 提前结束。

`--member-compact off` 用于用量报得不可信的路由。成员 CLI 按路由报回来的 token 数决定什么时候压缩会话、什么时候把下一个请求判为过长而拒发。2026-11-27 用户设置里的那条路由，在新会话的第一个请求上报了 40 万到 110 万的缓存读取 token，而请求实际大小约 4 万到 8.5 万，结果成员要么把题目说明压缩掉，要么当场以「Prompt is too long」（`blocking_limit`）退出，那几组都是 0 分。`off` 给成员设 `DISABLE_AUTO_COMPACT=1` 和 `CLAUDE_CODE_BLOCKING_LIMIT_OVERRIDE`（`members.COMPACT_OFF_ENV`）：不再按这些数压缩，也不再按它们拒发；真过长的请求会在 API 那头失败，成员开新会话重新启动。默认 `cli`（CLI 自己的做法）。这样跑出来的标价估算会被虚报的缓存读取抬高。

`--snapshot-every N`：每 N 秒、以及结束时各存一次工作目录相对起点提交的改动（二进制 git 补丁，用单独的 index 和对象库，不动成员自己的仓库；不含 `build/`）。补丁在 trial 的 agent 目录里，叫 `snapshots.tgz`，留着事后评分（分数随时间曲线、到最终分的时间）。题目镜像里要有 git（两道玩具题没有，PyG 和 Glaze 的题有）。

团队的共享文件夹 `/orgbench/team`（计划、请求、用例、报告）每次运行结束时原样存一份：在 trial 的 agent 目录里，叫 `team.tgz`，不含 `target/` 和 `node_modules/`；打包后超过 20 MB 就不存（agent 汇总里的 `team_folder` 会写明）。

## 每次运行留下什么

运行目录 `runs/<时间>-<模式>/` 里有这些：

- `config.json`：全部参数和开关；
- `attempts.jsonl`：每次做题一行，记题目、用的 harness 提交、分数、每项过没过、用量和 Harbor 任务目录；
- `improve.jsonl`：每次改进一行，记前后提交、退出码、用时、用量、harness 规模；
- `harness/`：harness 版本库，每次改进是一个提交；
- `harness-versions/<提交>/`：每次做题实际用到的 harness 内容；
- `memory/<尝试>/in|out/`：做题方笔记在每次做题前后的快照；
- `state/`：在做题之间带过去的东西（笔记、会话编号、代码包）；
- `harbor/`：Harbor 的原始任务目录，里面有成员输出流、命令记录、评分日志；
- `report.zh-CN.md`：分数和用量表、每次改进、每一项过没过。
