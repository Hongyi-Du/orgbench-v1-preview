# 题目接入条件

任何题源的题，只要每道题都满足下面的条件，就能接进 OrgBench。条件尽量写成程序能查的形式：查过的题进题池，所有实验都在题池上跑。没过的题写明卡在哪一条，不靠人工挑。

2026-12-02 起草。依据：设计总纲（2026-10-19）的六条建题要求、11 月拼合大题的入库规则、12 月接入新题源时遇到的问题。

## 一、每道题都要满足

| # | 条件 | 为什么 | 怎么查 |
|---|---|---|---|
| 1 | **格式和许可**：Harbor 任务格式（task.toml、题面、环境镜像、评分程序、参考解）；题源许可允许改编后再发布 | 别人能原样复现 | 静态（format）；许可按题源核对 |
| 2 | **镜像固定**：做题和评分用的镜像，用摘要（sha256）或明确的版本标签固定 | 镜像一变，分数就不可比 | 静态（pinned）。可在接入时补：把验证过的那份镜像的摘要写进 task.toml |
| 3 | **只用程序评分**：评分是确定的代码，不调用大模型，不读做题过程的轨迹 | 分数不随评分模型变，任何 agent 框架都能接 | 静态（grading：扫 tests/ 和 task.toml 里的环境变量） |
| 4 | **自给自足、能并行**：每次运行只用自己启动的容器（题目自带的数据库等服务也算）；不连跨运行共享、会被改写的外部服务 | 组织实验要多个成员同时干，多组实验要交替跑 | 静态（services）；动态：每个题源抽两道题，两次参考解同时跑 |
| 5 | **断网可做、答案拿不到**：断网后参考解仍拿满分；测试和参考解不在做题容器里（包括镜像历史层和 git 历史） | 防止下载上游的目标版本，或直接读到答案 | 静态（构建时不拷 tests/、solution/）；动态：断网跑参考解，扫镜像里的答案文件 |
| 6 | **评分有效、稳定**：断网下参考解拿满分、空白提交得 0，各跑 3 次结果一致 | 分数要真反映做没做对，而且不抖 | 动态 |
| 7 | **资源写明、放得下**：CPU、内存、磁盘、GPU 和做题、评分时限都写在 task.toml 里，测量机器装得下 | 不同组织拿到一样的资源 | 静态（resources；本机：32 核，Docker 约 93 GiB 内存，1 块 32 GB 显存的 GPU） |
| 8 | **有余量、分得出高低**：在实验用的配置下（模型、人数、时限），单人基线既不是 0 也没满分；记下分数的分级（分阶段、加权项，还是只有对错两档） | 分得出不同的组织做法；总纲要求单人明显低于满分，默认低于 80% | 标定：每个实验配置在题池上各跑一次 |
| 13 | **名字齐全**（2026-12-12 加）：要新通过的测试里，至少 80% 不用猜名字、猜包、猜改过的参数就能过。题面提到过，或起始仓库里出现过，就算给了 | 不然分数量的是「猜不猜得中原作者起的名字」，分数低不代表题难 | 静态：`scripts/unstated_names.py`，起始仓库的词表由 `scripts/repository_words.py` 取 |

第 13 条的来历：LoLBench 第一轮探测（2026-12-12，Gemini 4 Hydrogen，5 道）一道没过，其中 4 道的隐藏测试用了题面和仓库里都没有的名字（不靠猜最多能过 0%、0%、11%、22%），重评交付物时的编译错误报的也正是这些名字。只从外面运行程序的题（例如 ProgramBench）天然满足这一条。详见 [frontier-sources.zh-CN.md](frontier-sources.zh-CN.md)。

第 5 条的来历：Harbor 0.24 默认让题目容器上网，RoadmapBench 和 TB 4.1 的题都没关。我们查了 491 份成员命令记录，没有人在做题时下载过代码。但正式版一律断网跑，所以这条要检查。

参考解或评分要联网装包的题，过不了第 5 条，不收（第一例是 2026-12-02 的 RoadmapBench mko-7.0.0，参考解要用 `yarn install` 装一个新依赖，断网后参考解 0 分、空白提交也是 0 分）。放开包仓库不行，因为包仓库里也有这个项目自己的目标版本。把这些包预先装进做题镜像也不做：参考解新加的包是它解法的一部分，题面又很少点名（下面 Terminal-Bench 4.1 的 6 道一道都没点名），装进镜像等于把一部分答案交给做题的人。这一条取代 c2cfefe（2026-12-02）里「做依赖层再接入」的打算。总的原则：接入时只能改题目怎么跑（用摘要固定镜像、断网以及怎么落实断网），不能改做题的人拿到什么、评分查什么。

环境里有好几个服务的题，原样也过不了第 5 条。Harbor 0.24 的断网模式把所有没自己声明网络的服务，都塞进同一个出网管控容器的网络里：声明了对内端口（expose）的服务起不来（Docker 报「conflicting options: port exposing and the container type network mode」），服务之间也没法再按名字互相访问（第一批是 2026-12-02 的 5 道 Terminal-Bench 4.1 题，每道 2–6 个服务）。题目自己声明的网络，Harbor 不动。所以接入时把这道题的所有服务（包括做题容器）放进同一个不通外网的内部 Docker 网络，再重跑断网检查，同时从做题容器里试连一个外部地址，确认连不上。这 5 道题这样接入后都通过了（见下面第二阶段）。

## 二、拼合大题另加

把同一个仓库连续几个版本拼成一道组织题时，另外要满足：

| # | 条件 | 怎么查 |
|---|---|---|
| 9 | **依赖是真的**：后面版本的测试在起点代码上，因为缺前面版本新加的东西而失败（至少一项） | 导出器（`scripts/export_intake.py`）在起点上逐项评分 |
| 10 | **保留权重过半**：静态筛掉「测试用到、题面从没提过」的名字以后，保留的计分项权重至少占一半 | 导出器 |
| 11 | **大小写明**：按成员的上下文窗口量，写进题目说明 | 导出器 |
| 12 | **能同时开工**：所有部分一次给出，大家共享一个工作区，没有全局锁 | 题目结构 |

## 三、只记录、不卡准入

- **污染**：上游版本或题目的发布日期，对照所用模型的知识截止日期；报告最终补丁和参考补丁的相似度。

## 四、现在的结果（静态部分，2026-12-02）

`python scripts/admission_static.py <题源列表.json> <输出目录>`，结果在 `S:/Codex/Outputs/orgbench-formal-v1-intake-20261201/admission-static/`。

| 题源 | 许可 | 题数 | 静态全过 | 没过的条件 | 网络（题目声明的） | 分数分级 |
|---|---|---|---|---|---|---|
| RoadmapBench | MIT | 115 | 0 | 第 2 条：115 道镜像没带版本号（默认取最新），接入时用摘要固定 | 全部是默认的「可上网」 | 分阶段（3–12 个） |
| Terminal-Bench 4.1 | Apache-2.0 | 66 | 66 | — | 全部是默认的「可上网」 | 只有对错两档（37 道写明全过才得分，其余 29 道待动态确认） |
| TheAgentCompany | MIT | 174 | 0 | 第 3 条：评分环境接了大模型（LITELLM_*），还要读做题轨迹（TAC_TRAJECTORY_PATH）；第 4 条：所有题共用一套 GitLab、Plane、OwnCloud、RocketChat 服务（SERVER_HOSTNAME） | 可上网 | 检查点部分分 |

不在表里的：DeepSWE 下载有门槛、没写许可，不满足第 1 条。

### 动态第一轮（2026-12-02）

断网，每道题参考解和空白提交各跑一次，共 42 道：RoadmapBench 8 个仓库（tpl、plr、opt、mko、prm、fbr、ktx、rat）各取最新的两个版本，共 16 道；Terminal-Bench 4.1 第一批 26 道（只用 CPU、内存不超过 8 GB、专家用时不超过 4 小时、每个类别最多 4 道、不含 Epoch 点名有问题的题）。结果在 `S:/Codex/Outputs/orgbench-formal-v1-intake-20261201/admission-dynamic-02/`。

| 题源 | 题数 | 通过 | 没过（第 5 条）：做题或评分时要联网装包 | 没过（第 5 条）：多服务断网起不来 | 没过（第 6 条）：其他 | 我们检查脚本的毛病，要重查 |
|---|---|---|---|---|---|---|
| RoadmapBench | 16 | 10 | 6 | 0 | 0 | 0 |
| Terminal-Bench 4.1 | 26 | 11 | 6 | 5 | 1 | 3 |

- 联网装包：RoadmapBench 里，mko-7.0.0 和 prm-7.0.0 的参考解要加新的 npm 包；fbr-2.43.0、ktx-0.13.0、ktx-0.15.1 要下载参考解 go.mod 里写的 Go 模块；rat-0.28.0 要拉 crates 索引。断网后参考解只拿到 0 到 0.75。Terminal-Bench 4.1 里，cad-model、music-harmony、protein-autointerp-disulfide、foodstuff-beta-activity、gsea-proteomics 的参考解要用 pip 或 uv 装 Python 包，vllm-deepseek-streaming 要用 apt 装 `patch`，断网后都是 0 分。这 12 道都不收。
- 多服务：intrastat-meldung、legacy-utility-triage、freight-dispatch-shift、nextjs-performance、kv-live-surgery 起不来（见第 5 条下面那段）。
- 其他：vpp-loss-divergence 的评分在单独的评分容器里跑，评参考解时导入 `nemo.lightning` 失败（原因在第二阶段查清：是我们这边的问题，不是题目的）。
- 重查：freecad-platform-drawing、shadow-relay、payments-pipeline-fix 没开跑就被拒了，因为我们的检查用 Windows 本地编码读 task.toml（已在 61ea0a6 修好），第二轮之前先重查。
- 扫镜像：扫过的 39 个做题镜像里都没有测试文件、参考解或答案文件。RoadmapBench 每个镜像的工作目录里只有起点版本那一个 git 标签（历史只到起点）。

### 第二轮、第二批和题池第二版（2026-12-02 到 12-03）

- 第二轮：第一轮通过的题各再跑两次，3 次结果全部一致（参考解 1.0，空白提交 0）。重查的 3 道里，freecad-platform-drawing 和 shadow-relay 通过；payments-pipeline-fix 的参考解要用 pip 装包，不收。
- 5 道多服务的题改成题目自己声明的内部网络后，第一、二轮都通过。外网探针（一个替身 agent，用 python3、curl、wget、node 去连公网 HTTPS 页面）在每道通过的题的做题容器里都连不上外网。
- vpp-loss-divergence 的评分出错是我们这边的问题，不是题目的：Harbor 搬成员改动的文件时，在我们很深的输出目录下路径超过了 Windows 260 个字符的上限，有两个目录没搬到单独的评分容器里。换短目录后 3 次都通过。
- 第二批：Glaze（14 道）、PyG（10 道）、fal（5 道）的 29 道 RoadmapBench 题全部通过。剩下的 40 道 Terminal-Bench 4.1 题过了 29 道。没收的：6 道做题或评分要联网装包（fin-saccr-rwa、hof-topology-interpenetration、lake-temp-glm、live-database-cutover、satb-audio-transcription、telecom-entity-resolution）；medical-claims-processing 的做题镜像里有 /tests 目录（第 5 条）；cumulative-layout-shift 指定了一个技能目录，Harbor 只把它交给声明支持技能的 agent，我们的组织代理暂时还不支持；fp8-rmsnorm-gemm（要 GPU）参考解 0 分，原因没查清；jax-speedrun-gpu 和 math-eval-grader（要 GPU，镜像很大）扫镜像超过 600 秒，没判定。
- **题池第二版 87 道。** RoadmapBench 39 道，10 个仓库、5 种语言（C++：glz 14、tpl 2；Python：pyg 10、fal 5、plr 2、opt 2；TypeScript：mko 1、prm 1；Go：fbr 1；Rust：rat 1）；Terminal-Bench 4.1 48 道（其中 5 道是改了网络的多服务题）。Epoch 点名的 4 道（bun-sourcemap-leak、distributed-dedup、embedding-drift-monitor、freecad-impeller）过了这些检查，但这些检查看不出评分会不会放过错的做法，结果单独列。
- 难度标定 v1（1 名 Claude Haiku 4.5、空 harness、1200 秒、断网）：10 道新 RoadmapBench 题平均 0.30（6 道有余量、1 道满分、3 道 0 分）；题池第一版里的 19 道 Terminal-Bench 题全是 0，要换更强的模型或给更长时间才分得出做法的高低。
- Terminal-Bench 标定换 Claude Sonnet 5.5（其余配置不变，题池第二版全部 48 道 Terminal-Bench 题，2026-12-05）：48 道对 4 道（vpp-loss-divergence、embedding-drift-monitor、react-lead-form、batched-eval-parity），标价 12.38 美元。所有成员都在时限前自己收工（42 个在 5 分钟内，中位数 76 秒，只用了 14% 的时间），收工时都写了还有什么没做。成员拿到的说明是还剩大约 20 分钟，而这些题是按几小时设计的（题目自己的时限最长 8 小时；coq-block-bound 的题面写着 28800 秒，成员做了 37 秒就放弃，说大约 20 分钟内做不完）。Epoch 点名的 embedding-drift-monitor 39 秒就过了。有 3 道题的输入是要看的 PNG 图（freecad-platform-drawing、layout-config-recreation、layout-config-recreation2）：成员只能通过 shell 工具和写文件工具碰环境，它自己的读文件工具读的是这台电脑，不是题目容器，所以 Sonnet 成员看不到这 3 道的图（「这 3 道在这套 harness 里做不了」一句作废，见下面 Opus 一条）。下一步：同样的标定换 Claude Opus 5.5。
- 难度标定 v1b（配置同 v1，第二批的 29 道 RoadmapBench 题，2026-12-05）：平均 0.19，18 道有余量、11 道 0 分、没有满分，标价 25.33 美元。PyG 10 道里 9 道有余量（平均 0.33），Glaze 14 道里 7 道（0.13），fal 5 道里 2 道（0.10）。和 Terminal-Bench 标定一样，所有成员都在时限前自己收工（中位数 324 秒，用了 28% 的时间）。加上 v1，这个配置下 39 道 RoadmapBench 题有 24 道满足第 8 条：C++ 8 道（glz 7、tpl 1），Python 15 道（pyg 9、fal 2、plr 2、opt 2），TypeScript 1 道（prm）；另外 15 道（14 道 0 分，含仅有的 Go 题、Rust 题和 mko；tpl-5.1.0 满分）要换配置才能进实验。
- Terminal-Bench 标定换 Claude Opus 5.5（只换模型，其余同 Sonnet 标定，同样 48 道，2026-12-05）：48 道对 6 道（freecad-platform-drawing、heat-pump-warranty、embedding-drift-monitor、mp-checkpoint-consolidation、distributed-dedup、batched-eval-parity），标价 35.65 美元。和 Sonnet 重合 2 道；Sonnet 对的 vpp-loss-divergence 和 react-lead-form 换 Opus 没过，所以这个配置下至少有 8 道能过，每道只见过一次。成员还是全在时限前自己收工（中位数 163 秒，用了 22% 的时间）；48 份收工报告里有 18 份把停下归到时间上（「时间用完了」「我只有大约 20 分钟」），有的才做了一两分钟（coq-block-bound 22 秒，pretrain-shard-corruption 102 秒）。公开的 Terminal-Bench 4.1 成绩（Opus 5.5 约 66%，Gemini 4 Neon 65.2%）是按题目自己的时限跑的（几乎每道 task.toml 都是 28800 秒），所以这个题源在这里贴着地板，最可能的原因是告诉成员只有 20 分钟，不是模型。freecad-platform-drawing 的 Opus 成员其实看到了图：它在容器里把图转成小 JPEG，用 shell 工具打印成 base64，再在主机上用 CLI 允许在自己文件夹里跑的命令解码，然后读这个文件。随后查了这几次标定、官僚化实验和单人对团队实验里全部成员的记录：放行的主机端操作都没出成员自己的文件夹和它自己的 Claude 会话文件（题目文件夹、测试和参考答案都没碰），其余被拒（Opus 这次放行 5 次、拒 3 次）。formal-crypto 的成员读密码源码时被模型的安全分类器打断。接下来排队（同时只跑一份重的，排在单人对团队之后）：按本人定的顺序（Sonnet，然后 Opus 或 Gemini Carbon/Neon）用 agy 上的 Gemini 4 Neon（high）跑同样的标定；再给 Opus 3600 秒、如实告知，检验时间（对的题从 6 道升到 12 道以上：是时间把这个题源压在地板上，Terminal-Bench 的实验用更长时限；还在 6 道左右：不是时间，下一步管成员自己收工，用 --keep-going）。

## 五、动态部分怎么跑

1. **第一轮**：断网，各跑一次参考解和空白提交；没过的剔除，写明原因。
2. **第二轮**：第一轮过了的再各跑两次，凑满 3 次（第 6 条）。
3. **扫镜像**：在做题镜像里找测试文件、参考解和上游 git 历史（第 5 条）。
4. **并行**：每个题源抽两道题，两次参考解同时跑（第 4 条）。
5. **标定**：每个实验配置在通过的题上跑一次，留下有余量的（第 8 条）。

重的评测同一时间只跑一份，排在正在跑的实验后面。

## 六、各题源的结论

- **RoadmapBench**：静态只差镜像固定，接入时补上。动态第一轮 16 道过了 10 道；没过的 6 道都是断网装不上新依赖，按第 5 条不收。
- **Terminal-Bench 4.1**：静态全过。分数只有对错两档，靠多道题、多跑几次来区分做法。Epoch 点名有问题的题，会在动态检查里查一遍；没被筛掉的，我们单独列出来说明。动态第一轮 26 道过了 11 道：6 道参考解断网装不上包（不收），5 道多服务的题在 Harbor 断网模式下起不来（改成题目自己声明内部网络后再查），1 道评分出错，3 道等重查。
- **TheAgentCompany**：现在不满足第 3、4 条，不接。要满足，得给每次运行单独起一套内网服务（每套约 30 GB），并且只保留不靠大模型的检查点。条件满足了再跑。
