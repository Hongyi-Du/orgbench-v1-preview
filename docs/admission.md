# Task admission

Any task source can be ported into OrgBench when each of its tasks meets the conditions below. The conditions are
written so that a program can check them: tasks that pass enter the task pool, and every experiment runs on the pool.
A task that fails is reported with the condition it fails; no task is picked by hand.

Drafted 2026-12-02 from the design proposal's six build requirements (2026-10-19), the intake rules for composed
tasks (November 2026) and what porting new sources in December showed. Chinese version: [admission.zh-CN.md](admission.zh-CN.md).

## 1. Every task

| # | Condition | Why | How it is checked |
|---|---|---|---|
| 1 | **Format and license**: Harbor task (task.toml, instruction, environment image, verifier, reference solution); the source's license allows redistributing adapted tasks | others can reproduce the runs | static (`format`); license per source |
| 2 | **Pinned images**: the agent and verifier images are pinned by digest or an explicit version tag | a changed image makes scores incomparable | static (`pinned`); fixable when porting by writing the validated image's digest into task.toml |
| 3 | **Program-only grading**: the verifier is deterministic code; it calls no language model and reads no agent trajectory | scores do not depend on a judge model, and any agent framework can be plugged in | static (`grading`: tests/ and the task.toml environment tables are scanned) |
| 4 | **Self-contained and parallel-safe**: a run uses only containers it starts itself (task-local services count); no shared, mutable external service | organizations need several members working at once, and experiments interleave runs | static (`services`); dynamic: per source, two concurrent reference runs on a sample |
| 5 | **Solvable offline, answer unreachable**: the reference solution still gets full marks with the network off; tests and reference solution are absent from the agent's container, including image layers and git history | prevents downloading the upstream target version or reading the answer | static (no `COPY` of tests/ or solution/); dynamic: offline reference run, image scan for answer files |
| 6 | **Valid and stable grading**: offline, the reference solution gets full marks and an empty attempt gets 0, three times each with identical results | scores must reflect correctness and must not flicker | dynamic |
| 7 | **Declared resources that fit**: CPUs, memory, disk, GPUs and the agent and verifier time limits are declared in task.toml and fit the measuring machine | every organization gets the same resources | static (`resources`) |
| 8 | **Headroom and granularity**: under the configuration an experiment uses (model, members, time limit), a single-agent baseline is neither at 0 nor at full marks; the score's granularity (phases, weighted items, or pass/fail) is recorded | approaches must be distinguishable; the design proposal asks for single agents clearly below full marks (default below 80%) | calibration: one run per experiment configuration on the pool |
| 13 | **Names are given** (added 2026-12-12): at least 80% of the tests that must start to pass can be passed without guessing a name, a package or a changed parameter list. A name is given when the statement mentions it or the starting repository contains it | otherwise the score measures how well the solver guesses the original author's names, and a low score says nothing about difficulty | static: `scripts/unstated_names.py`, with the starting repository's words from `scripts/repository_words.py` |

Where condition 13 comes from: in our first LoLBench probe (2026-12-12, Gemini 4 Hydrogen, five tasks), none was
solved, and in four of the five the hidden tests use names that neither the statement nor the repository contains
(reachable share 0%, 0%, 11% and 22%). The compile errors of the graded hand-ins name the same identifiers. Tasks that
only run a program from outside, such as ProgramBench's, meet the condition by construction. See
[frontier-sources.md](frontier-sources.md).

Why condition 5 exists: Harbor 0.24 lets task containers reach the internet by default, and neither RoadmapBench nor
Terminal-Bench 4.1 tasks turn it off. In 491 member command logs of our runs, no member downloaded code while solving,
but the formal benchmark runs every task offline, so the condition is checked.

A task whose reference solution or grader fetches packages over the network fails condition 5 and is not admitted
(first case, 2026-12-02: RoadmapBench mko-7.0.0, whose reference solution runs `yarn install` for a new dependency;
offline it got 0 and the empty attempt 0). Opening the package registries is not a fix, because a registry also serves
the target release of the project itself. Putting the packages into the agent's image is not done either: the packages
a reference solution adds are part of its approach, and the instructions rarely name them (none of the six
Terminal-Bench 4.1 cases below), so the image would hand the agent part of the answer. This replaces the plan of
c2cfefe (2026-12-02) to port such tasks with a dependency layer. In general, porting may change how a task runs (the
image pinned by digest, the network turned off and how that is enforced), never what the agent is given or what the
grader checks.

A task whose environment has several services also fails condition 5 as packaged. Harbor 0.24's offline mode moves
every service that declares no network of its own into the network namespace of one egress-control container, so a
service that exposes ports cannot start (Docker: "conflicting options: port exposing and the container type network
mode") and the services can no longer reach each other by name (first cases, 2026-12-02: five Terminal-Bench 4.1 tasks
with 2–6 services each). Harbor leaves a network that the task declares itself as it is, so porting puts all of the
task's services, the agent's container included, on one internal Docker network (no route out); then the offline
checks are run again, together with a probe from the agent's container that an outside address cannot be reached.
All five pass after this port (stage 2 below).

## 2. Composed organization tasks

When consecutive releases of one repository are merged into one organization task:

| # | Condition | How it is checked |
|---|---|---|
| 9 | **Real dependencies**: on the starting code, at least one later release's test fails because it needs something an earlier release added | the exporter (`scripts/export_intake.py`) grades item by item on the start |
| 10 | **Retained weight at least half**: after statically screening out names the tests use but the instructions never mention, the retained graded items carry at least half of the weight | exporter |
| 11 | **Declared size**: measured in members' context windows and stated in the task | exporter |
| 12 | **Concurrent work possible**: all parts released at once, one shared workspace, no global lock | task structure |

## 3. Recorded, not required

- **Contamination**: upstream release or task creation dates against the models' knowledge cutoffs; similarity of
  the final patch to the reference patch.

## 4. Current results (static part, 2026-12-02)

`python scripts/admission_static.py <sources.json> <out_dir>`.

| Source | License | Tasks | Pass static | Failed conditions | Declared network | Granularity |
|---|---|---|---|---|---|---|
| RoadmapBench | MIT | 115 | 0 | 2: all images are untagged (latest); pinned by digest when ported | default (public) | phases (3–12) |
| Terminal-Bench 4.1 | Apache-2.0 | 66 | 66 | — | default (public) | pass/fail (37 declare all-pass; 29 to be confirmed) |
| TheAgentCompany | MIT | 174 | 0 | 3: the grader environment wires a language model (LITELLM_*) and reads the agent trajectory (TAC_TRAJECTORY_PATH); 4: all tasks share one GitLab/Plane/OwnCloud/RocketChat stack (SERVER_HOSTNAME) | public | checkpoints with partial credit |

Not listed: DeepSWE is gated and states no license (condition 1).

### Dynamic part, stage 1 (2026-12-02)

Offline, one reference run and one empty run per task, on 42 tasks: the 16 tasks of the two newest releases of eight
RoadmapBench repositories (tpl, plr, opt, mko, prm, fbr, ktx, rat) and 26 Terminal-Bench 4.1 tasks (subset 1: CPU only,
at most 8 GB of memory, expert time at most 4 h, at most 4 per category, none of the tasks Epoch flagged). Results in
`S:/Codex/Outputs/orgbench-formal-v1-intake-20261201/admission-dynamic-02/`.

| Source | Tasks | Pass | Fail (condition 5): packages fetched while solving or grading | Fail (condition 5): several services offline | Fail (condition 6): other | Rerun after a bug in our check |
|---|---|---|---|---|---|---|
| RoadmapBench | 16 | 10 | 6 | 0 | 0 | 0 |
| Terminal-Bench 4.1 | 26 | 11 | 6 | 5 | 1 | 3 |

- Packages: in RoadmapBench, the reference solutions of mko-7.0.0 and prm-7.0.0 add npm packages; fbr-2.43.0,
  ktx-0.13.0 and ktx-0.15.1 need Go modules their reference go.mod asks for; rat-0.28.0 needs the crates index. Offline
  the reference solution got 0 to 0.75. In Terminal-Bench 4.1, the reference solutions of cad-model, music-harmony,
  protein-autointerp-disulfide, foodstuff-beta-activity and gsea-proteomics install Python packages (pip or uv) and
  vllm-deepseek-streaming installs `patch` with apt; offline they got 0. None of these twelve tasks is admitted.
- Several services: intrastat-meldung, legacy-utility-triage, freight-dispatch-shift, nextjs-performance and
  kv-live-surgery did not start (see the paragraph under condition 5).
- Other: the separate verifier container of vpp-loss-divergence fails to import `nemo.lightning` when grading the
  reference solution (cause found in stage 2: our setup, not the task).
- Rerun: freecad-platform-drawing, shadow-relay and payments-pipeline-fix were refused before running because our check
  read task.toml in the Windows locale (fixed in 61ea0a6); they are rerun before stage 2.
- Image scan: no test files, reference solutions or answer files in any of the 39 scanned agent images. In each
  RoadmapBench image the only git tag in the work directory is the starting release (history up to the start).

### Stage 2, the second batch and pool v2 (2026-12-02 to 2026-12-03)

- Stage 2: every task that passed stage 1 ran twice more; all three runs agreed for all of them (reference 1.0, empty
  attempt 0). Of the three rerun tasks, freecad-platform-drawing and shadow-relay pass; the reference solution of
  payments-pipeline-fix installs a package with pip (not admitted).
- The five several-service tasks pass stages 1 and 2 after the port (every service on one internal network the task
  declares itself). The network probe (a stand-in agent that tries to fetch public HTTPS pages with python3, curl,
  wget and node) found the internet unreachable from the agent's container of every admitted task.
- vpp-loss-divergence's verifier error came from our setup, not the task: Harbor's artifact copy produced paths over
  the Windows limit of 260 characters inside our deep output folders, so two folders of the agent's changes never
  reached the separate grading container. From a short folder it passed three times.
- Second batch: all 29 RoadmapBench tasks of Glaze (14), PyG (10) and fal (5) pass. Of the other 40 Terminal-Bench 4.1
  tasks 29 pass. Not admitted: 6 fetch packages while solving or grading (fin-saccr-rwa, hof-topology-interpenetration,
  lake-temp-glm, live-database-cutover, satb-audio-transcription, telecom-entity-resolution); medical-claims-processing
  has a /tests folder in the agent's image (condition 5); cumulative-layout-shift names a skills directory, which
  Harbor hands only to agents that declare skills support, and the OrgAgent does not yet; fp8-rmsnorm-gemm (GPU): the
  reference solution got 0, cause not established; jax-speedrun-gpu and math-eval-grader (GPU, large images): the image
  scan timed out at 600 s, not decided.
- **Pool v2: 87 tasks.** RoadmapBench 39 from 10 repositories in 5 languages (C++ glz 14, tpl 2; Python pyg 10, fal 5,
  plr 2, opt 2; TypeScript mko 1, prm 1; Go fbr 1; Rust rat 1) and Terminal-Bench 4.1 48 (5 of them ported
  several-service tasks). The four tasks Epoch flagged (bun-sourcemap-leak, distributed-dedup, embedding-drift-monitor,
  freecad-impeller) pass these checks, which cannot show whether a verifier accepts wrong work; they are reported
  apart.
- Calibration v1 (one Claude Haiku 4.5 member, empty harness, 1200 s, offline): on the 10 newer RoadmapBench tasks
  the mean reward is 0.30 (6 with headroom, 1 full, 3 at 0); all 19 Terminal-Bench tasks of pool v1 got 0, so they need
  a stronger model or more time before they can tell approaches apart.
- Terminal-Bench calibration with Claude Sonnet 5.5 (same configuration otherwise; all 48 Terminal-Bench tasks of pool
  v2; 2026-12-05): 4 of 48 pass (vpp-loss-divergence, embedding-drift-monitor, react-lead-form, batched-eval-parity),
  $12.38 list. Every member ended its turn before the limit (42 within 5 minutes, median 76 s, 14 % of the time
  used), each with a report of what it had not done; the member is told it has about 20 minutes, while these tasks
  are written for hours (task limits up to 8 h; coq-block-bound's text says 28800 s, and its member gave up after 37 s,
  writing that it could not finish in about 20 minutes). embedding-drift-monitor, one of the four Epoch flagged,
  passed in 39 s. Three tasks give their input as a PNG the agent has to look at (freecad-platform-drawing,
  layout-config-recreation, layout-config-recreation2); members reach the environment only through a shell tool and a
  file-write tool, and their own file reader reads the host, not the container, so the Sonnet members could not look
  at these three (the statement that they cannot be solved in this harness is void: see the Opus item below). Next:
  the same calibration with Claude Opus 5.5.
- Calibration v1b (configuration of v1; the 29 RoadmapBench tasks of the second batch; 2026-12-05): mean reward 0.19;
  18 tasks with headroom, 11 at 0, none at full marks; $25.33 list. PyG has headroom on 9 of 10 tasks (mean 0.33),
  Glaze on 7 of 14 (0.13), fal on 2 of 5 (0.10). As in the Terminal-Bench calibration, every member ended its turn
  before the limit (median 324 s, 28 % of the time used). With v1, condition 8 holds for this configuration on 24 of
  the 39 RoadmapBench tasks: C++ 8 (glz 7, tpl 1), Python 15 (pyg 9, fal 2, plr 2, opt 2), TypeScript 1 (prm). The
  other 15 (14 at 0, among them the only Go and Rust tasks and mko; tpl-5.1.0 at full marks) need another
  configuration before an experiment uses them.
- Terminal-Bench calibration with Claude Opus 5.5 (the Sonnet calibration with only the model changed; same 48 tasks;
  2026-12-05): 6 of 48 pass (freecad-platform-drawing, heat-pump-warranty, embedding-drift-monitor,
  mp-checkpoint-consolidation, distributed-dedup, batched-eval-parity), $35.65 list. Two passes are shared with Sonnet;
  Sonnet's vpp-loss-divergence and react-lead-form fail with Opus, so at least 8 of the 48 can pass under this
  configuration, each seen once. Again every member ended its turn before the limit (median 163 s, 22 % of the time
  used), and in their final reports 18 of the 48 tie the stop to time ("I ran out of time", "I had about 20
  minutes"), some after a minute or two (coq-block-bound 22 s, pretrain-shard-corruption 102 s). The public
  Terminal-Bench 4.1 figures (about 66 % for Opus 5.5, 65.2 % for Gemini 4 Neon) come from runs with the tasks' own
  limits (28800 s in almost every task.toml), so the stated 20 minutes, not the model, is the likeliest reason this
  source sits near the floor here. The Opus member of freecad-platform-drawing looked at the PNG after all: it turned
  the picture into a small JPEG in the container, printed it as base64 through the shell tool, decoded that text on
  the host with a command the CLI allows inside the member's own folder, and read the file there. Member host access
  was then checked in every member transcript of these calibrations and of the bureaucracy and solo-vs-team runs: no
  host-side call that went through reached past the member's own folder and its own Claude session files (task
  folders, tests and reference solutions untouched); the others were refused (Opus run: 5 went through, 3 refused).
  The formal-crypto member was stopped by the model's safety classifier while reading the cipher source. Queued next,
  one heavy run at a time after the solo-vs-team runs: the same calibration with Gemini 4 Neon (effort high) on agy,
  as the person ordered (Sonnet, then Opus or Gemini Carbon/Neon), then Opus with a 3600-s limit, told as it is, to
  test the time (6 → 12 or more passes: the time holds the source at the floor and Terminal-Bench experiments use the
  longer limit; near 6: the next lever is the members' own stop, --keep-going).

## 5. Dynamic checks

1. Screen: offline, one reference run and one empty run per task; failures are dropped with their reason.
2. Stability: two more runs of each for the survivors (three in all; condition 6).
3. Image scan: test files, reference solution and upstream git history in the agent image (condition 5).
4. Parallel runs: per source, two tasks with two concurrent reference runs (condition 4).
5. Calibration: per experiment configuration, one run on the surviving tasks; tasks with headroom stay (condition 8).

Heavy evaluations run one at a time, queued behind running experiments.
