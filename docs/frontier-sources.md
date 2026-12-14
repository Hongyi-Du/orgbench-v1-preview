# Tasks from existing frontier benchmarks

Chinese version: [frontier-sources.zh-CN.md](frontier-sources.zh-CN.md). Admission conditions: [admission.md](admission.md).

OrgBench does not write its own tasks. It takes benchmarks that are still hard for the newest models and adds a list of
parts, which turns a task for one solver into a task for an organization. This page says which sources were taken in, how
the parts are made, how a task is judged usable, and what was left out.

## 1. Rules

1. **The held-out set is frozen before any task is opened.** Whole projects, drawn with a fixed seed. Programs may admit
   and split held-out tasks; nobody reads their statements, tests or solutions, no method is tuned on them, and they are
   graded once.
2. **Only a part list is added.** Statement, tests and grading stay unchanged. The list has 4 to 8 parts with one
   sentence each, names no interface and no file, gives no order, and releases all parts at once. The single-member
   baseline gets the same list.
3. **The list comes from public material only.** The model that writes it sees nothing a solver does not see, and a
   program refuses names and quotes that are not in that material.
4. **Names first, difficulty second.** Every function, class or package name that a hidden test needs must occur in the
   statement or in the starting repository. Otherwise nobody who has not seen the original code can pass, and a low score
   says nothing about difficulty.
5. **A small first batch, without the large tasks.** No benchmark is run whole: some of its tasks are too large, too heavy
   or too hard to tell anything in an hour. The first pass takes about eight tasks below a size limit that is fixed before
   anything runs (ProgramBench: 20,000 lines of program code). Then the work stops and somebody looks at the result.

## 2. Four sources

| Source | Task | License | Granularity | Verdict |
|---|---|---|---|---|
| **ProgramBench** | rebuild a command-line program from its executable and documentation | MIT | 300 to 14,000 behaviour tests a task | main source |
| **LoLBench** | implement a written proposal in a large open-source system | MIT | 2 to 290 tests a task; in compiled languages one mismatch costs a whole package | only tasks that pass the name rule |
| **SWE-Marathon** | rewrite a whole system in another language or framework: Kubernetes in Rust, Next.js on Vite, a Java network tool, a Ruby web application | Apache-2.0 | 43 to 31,767 tests a task; the grader reports the share that passes beside an all-or-nothing reward | passes admission, but one current model does the four large tasks to 98 to 100 % in an hour (section 5) |
| **LoopsBench** | course labs, evolution of research code, sequences of pull requests | MIT | a few to several hundred units a task | most of the sequences are unusable |

### SWE-Marathon: which tasks

Nine of its 20 tasks rebuild or port a software system and need neither a GPU nor a model as judge. The split was frozen
on 2026-12-12 before any of them was opened: three held out (jax-pytorch-rewrite, rust-c-compiler, rust-java-lsp), six for
development. No published configuration solves more than 30 % of the 20 tasks in full.

| Development task | What a team rebuilds | Tests |
|---|---|---|
| kubernetes-rust-rewrite | ten crates, from the storage layer to kubectl; the reference has 216,000 lines of Rust | 1,407, of them 1,390 visible |
| biofabric-rust-rewrite | 16 subsystems of a Java network tool and its plugin, byte for byte | 450, of them 20 hidden |
| nextjs-vite-rewrite | routing, rendering, caching and server actions of Next.js 16 | 375 browser tests in 58 groups, of them 30 hidden |
| ruby-rust-port | a Ruby web application: pages, search, media, jobs, feeds, administration | 265 in 22 groups, all hidden; the Ruby original is there to compare with |
| wasm-simd, zstd-decoder | one interpreter, one decoder; too small to split | 31,767 and 43 |

The first four were meant to be too large for one person in the time limit of ten hours, and their parts are separate by
nature. Unlike ProgramBench, most tests are visible, so a team can measure its own progress. Section 5 shows what that does:
one current model finishes them in an hour.

`scripts/port_swe_marathon.py` ports them. Statement, tests and grader stay as they are, with these exceptions:

- **Time.** Our limit replaces the ten hours in the statement's one sentence about it and in the timer it points to.
- **Image.** Built once from the task's Dockerfile and kept under a tag that names its content, 2 to 6 GB a task. On
  Windows, clone the benchmark with `core.autocrlf=false`, or the build scripts break.
- **Repository.** The start state becomes the first commit of a Git repository; the images have none.
- **Machine.** Eight cores and at least 32 GB, because several members build at the same time. The single member gets the
  same.
- **Score.** The graders already count the share of the tests that pass; it is reported beside the reward for passing all
  of them. In the Kubernetes task one crate that does not compile costs every test.

Part lists come from the statement, the files of the work folder and what they say about themselves, the folders of the
reference and the names of the visible tests. All four suit an organization by the rule of section 4, both readings
agreeing: 7 or 8 parts, the largest with 19 to 28 % of the tests, 77 to 99 % of the tests need two or more parts.

### Why not LoopsBench

Its pull-request sequences have the right shape: 40 to 380 small requirements a task, each with its own tests. But in the
20 development tasks, 232 of the 945 units with tests (25 %) are graded by searching source files for the original
author's text. One requirement asks to restore the default volume to 50 %; its test wants the source to contain
`volume: 0.5, // 50%`, comment included. The share is 91 % and 95 % in the two Jenkins segments, up to 65 % in Navidrome,
and at most 6 % in eight of the nine ECharts segments.
Figures: `S:/Codex/Outputs/orgbench-frontier-intake-20261211/loopsbench-text-tests.json`.

## 3. LoLBench: names nobody told the solver

`scripts/unstated_names.py` lists the names of a task that

- the hidden tests use in code,
- only the reference solution defines (or that live in a package only it creates),
- the statement never mentions, and
- the starting repository does not contain (word lists by `scripts/repository_words.py`, read from the task's image).
  A lower-case name of a Go package is valid only inside that package, so the same word elsewhere does not count.

It also lists a function that exists at the start when the reference solution changes its parameters, a test calls it and
the statement never mentions it. In `opentofu_4` the solver kept the old parameters and none of the five tests compiled.

It then gives the share of the fail-to-pass tests that can be passed without guessing. In Go every test of the directory
is lost with one name, in Java every test of the module, in Rust of the crate, because nothing there compiles; in Python
it is counted test by test. Tasks below 80 % are not used: 34 of the 100, with every starting repository read.

**Example.** In `flink_9` the solver wrote every class the proposal asks for, with the right names. The tests import them
from the packages `…eventtime.function` and `…eventtime.timer`, which the proposal never mentions. The module does not
compile, and the 51 tests that passed before are lost as well.

`scripts/regrade.py` grades a hand-in again with the task's own grader and keeps the raw compile errors; that is how the
statements above were checked.

## 4. ProgramBench

`scripts/port_programbench.py` turns a task into a Harbor task that runs offline:

- **Image.** The benchmark's own solving image, pinned by digest. The original program can be run but not read or copied.
- **Statement.** The benchmark's prompt without the parts about one particular agent's command format, plus two
  paragraphs: what is handed in, and the second copy of the reference.
- **Second copy.** `compile.sh` must write its result to `./executable`, the place of the original program, so the first
  build destroys the reference for good. In a team one member's build takes it from everybody. The environment therefore
  keeps it at `/opt/reference/executable` too.
- **Grading.** `scripts/programbench_grade.py` runs the benchmark's evaluation steps in one container without network:
  empty, build, run the test groups. The Python and system packages that the tests' run scripts install from the network
  travel with the task; what the image already has stays in the image's version. Before every group pip packages, HOME and
  `/tmp` are put back, because the benchmark starts a new container for each. Prebuilt binaries in a hand-in are deleted
  first.
- **Calibration.** A few tests depend on the machine that recorded them, such as the size of a directory entry.
  `scripts/programbench_calibrate.py` leaves out the tests that the original program does not pass here; a task whose
  original program passes less than 95 % is not taken.
- **Admission.** The original program gets full marks twice, an empty hand-in gets 0.

**How heavy the environment is** (measured 2026-12-12). An image shows 4 to 7 GB, but 4.08 GB of it is a base that all
tasks share: the images of 97 tasks take 44 GB together, the median task adds 0.26 GB. Porting and one check take about
4 minutes a task without anybody's help. Grading containers used up to 0.7 GB of memory in a few samples (limit: 8 cores,
16 GB); what the members' containers use was not measured.

**Read why the original program fails before dropping a task.** The first version of the port always took the newest
packages and let the test groups share them. In caps-log one group's `pip install -U pytest` broke the plugin of the
image's `libtmux`, and that group and all after it gave no result: 88.7 %, rejected. `apt-get install` found nothing
offline (fselect lost 1,248 of 3,115 tests), and words after "pip install" in an error message were taken for packages
(xz was not ported). One task needs a MySQL server and a Python package built against it (skeema). With the packages in
place caps-log stands at 99.5 %, skeema at 99.6 %, fx at 99.2 %, xz at 99.9 %, tuc and nsh at 100 %. What is left has
causes outside the port: programs that need the network while they run (dog, gotests, revive, oranda, svd2rust), and
golden files that depend on the order in which the recording machine's file system lists a folder (igrep, fselect) or on
the size it gives a folder (dua-cli, parallel-disk-usage).

`scripts/program_parts.py` makes the parts: it collects the documentation and the help output in the image, a model writes
the list from that, and a separate reading assigns the hidden tests to the parts (never shown to a member). The rule for
"suits an organization" was fixed before its figures existed: no part is what more than 60 % of the tests are about, at
least 3 parts have 5 % or more, at most 10 % of the tests belong to no part, and at least 20 % need two or more parts.

## 5. Results

As of 2026-12-13 02:50 UTC. Every run uses Gemini 4 Hydrogen (high), offline, one run per task and configuration.

### LoLBench

- **Usable tasks.** Of the 100 tasks, the 55 that are large enough all pass admission (the graders of three Kafka tasks
  need the network for one jar); 40 suit an organization; 23 of those (16 development, 7 held out) also give the names.
- **First difficulty probe, without the name check.** None of five solved; new tests passed: 11 %, 0, 0, 0, 0. In four of
  the five the hidden tests use names nobody told the solver.
- **Second probe, five tasks with complete names.** None solved in full; new tests passed: 70 %, 4 %, 0 %, 37 %, 77 %
  (mean 37 %); every old test kept; 24 to 44 minutes, ended by the member itself. The 0 % is the changed parameter list
  described in section 3; the rule catches it since.

### ProgramBench, one member

- **Admission.** Of the first 14 tasks of the fixed order 11 are taken and 3 dropped (the original program passes only
  49 to 63 % of the tests on this machine). Of the 10 whose parts are checked, 9 suit an organization; one
  waits for the model quota.
- **Difficulty**, in two settings: the member decides when it is done, or it works a whole hour (asked to go on whenever
  it ends its turn).

| Task | Ends by itself | After | A whole hour | Minute 10 / 20 / 30 / 40 / 50 |
|---|---|---|---|---|
| mdbook | 0 % (does not build) | 95 s | 74.8 % | 13 / 75 / 75 / 75 / 75 |
| xcp | 98.1 % | 494 s | 95.6 % | 0 / 96 / 96 / 96 / 96 |
| treemd | 9.8 % | 89 s | 54.1 % | 0 / 0 / 0 / 54 / 54 |
| gdu | 1.8 % | 739 s | 85.2 % | 0 / 84 / 86 / 85 / 85 |
| xplr | 2.2 % | 480 s | 83.5 % (cut by the quota at minute 36) | – |

- No task is solved in full and the one-hour results lie between 54 % and 96 %, so ProgramBench is the main source (by the
  rule registered before the runs).
- **The score stops rising after 20 to 40 minutes, the work does not.** On mdbook the member wrote 23, 18 and 7 times to
  its files in the third, fourth and fifth ten minutes, and the score stayed at 74.8 %. It fixes what its own checks show,
  and they show little of what the hidden tests find. What limits it is seeing what is wrong; there is time left.

### ProgramBench, teams

One task, mdbook, four members, one hour:

| Setting | Pass rate | Minute 10 / 20 / 30 / 40 | Writes over a file another member wrote last (first 10 min / all) | List price |
|---|---|---|---|---|
| one member | 74.8 % | 13 / 75 / 75 / 75 | – | $7.88 |
| team, no rules | 85.2 % | 0 / 84 / 85 / 85 | 28 / 38 | $42.32 |
| team, no rules, run again | 77.2 % | 17 / 76 / 77 / 77 | 96 / 138 | $43.48 |
| team with 23 bureaucratic rules (relic-pre) | 82.6 % | 10 / 0 / 82 / 83 | 25 / 33 | $53.61 |

- **Two runs of the same organization lie 8 points apart.** In both the score stood at minute 30 while the editing went on
  to minute 50 and 56. The difference is in the first minute. In the better run one
  member wrote a plan at second 17, with an owner and the files for every part; in the other each member made a project
  skeleton of its own and at second 52 one of them removed the others' folders with `rm -rf`.
- One run on one task therefore cannot show a difference of 5 points; comparing organizations takes many tasks.
  The team runs on the other tasks were cut by the weekly model quota on 2026-12-12 at 16:33 UTC and are void. The
  question goes on in `pb-arms-02`, a trial of 8 tasks (planned for 16, cut by rule 5 after the second): teams of three, 30
  minutes (the score has levelled off by then), all organizations of a task at the same time.

(Writes are counted since 2026-12-13 with the edits that small Python programs make and without try-outs in folders of their
own; the first version of this table had 32 and 122 in the two rows without rules.)

### ProgramBench: a checking member without a strict instrument is a rubber stamp

Four pilots on mdbook, three members, 30 minutes, one run each:

| Setting | Pass rate | Writes over a file another member wrote last | List price |
|---|---|---|---|
| `plan-and-compare`, its rules as general guidance | 74.2 % | 43 | $11.10 |
| `plan-and-compare`, roles and enforced rules | 70.6 % | 7 | $11.68 |
| no organization, `strict-compare` | 89.2 % | 26 | $18.67 |
| `plan-and-compare` joined with `strict-compare` | 90.0 % | 18 | $14.25 |

- In the first pilot the members did not follow the organization, in the second they did to the letter: a plan at second 7, 18
  rounds of comparison by the member that only compares. The score was no better.
- **Every one of those comparisons passed, and 322 of the 1,097 hidden tests failed.** The comparing member's own scripts sent the
  output of both programs to `/dev/null` and looked at exit codes and at whether a few files exist. The failures were plain
  output: `clean` did not say what it removed, `build` logged nothing, the help named the program `mdbook` instead of
  `executable`. Nobody in the team saw any of it.
- `rulebooks/strict-compare/tools/compare.py` runs a case twice with the reference and once with the team's program, at the same
  path in an empty folder, and shows every difference in output, exit code and files. Sixteen plain cases written from the
  documentation differ in 15 cases on the second pilot's hand-in.
- With that tool in the team's hands the same setting passes 15 to 19 points more. The members ran it 154 and 141 times.
- SWE-Marathon shows the same from the other side (below): where strict tests come with the task, one member alone drives a
  much larger system to full marks.

Whether the organization matters once everybody can see what is wrong is what `pb-arms-02` asks: no tool, the tool, the tool
with a planned organization, the tool with a bureaucracy, and one member with the tool, on a first batch of 8 tasks.

### SWE-Marathon, one member

One Gemini 4 Hydrogen member, 60 minutes instead of the benchmark's ten hours; the curve from snapshots graded afterwards:

| Task | Minute 10 / 20 / 30 / 40 / 50 | After an hour | List price |
|---|---|---|---|
| ruby-rust-port | 98.5 / 98.5 / 98.5 / 98.5 / 98.5 | 98.5 %: 261 of 265 tests, all hidden | $7.07 |
| biofabric-rust-rewrite | 16 / 69 / 89 / 100 / 100 | solved in full, the 20 hidden tests included | $10.64 |
| nextjs-vite-rewrite | 0 / 89 / 98 / 100 / 100 | solved in full: 375 tests, the 30 hidden ones included | $7.78 |
| kubernetes-rust-rewrite | not graded yet | 99.9 %: 1,406 of 1,407 tests, 20,800 lines of Rust written | $12.38 |

- The hand-ins were read: the member's own code, written from the sources and the original's behaviour, no shortcut.
- The authors estimate 80 to 120 expert hours for the Ruby port. In their own sweep of mid-2026 (13 configurations, five trials
  each) at least 51 trials on BioFabric and 53 on the Ruby port failed.
- The rule registered before the probe (at least three of the four tasks between 2 % and 90 % after an hour) is not met: none
  is in that range. These tasks do not become the tier for long runs. What they can still measure is speed: where the curve is steep, an
  organization that works in parallel reaches the same point earlier.

`scripts/program_report.py` computes these figures from the run records; `scripts/grade_program_snapshots.py` grades the
snapshots taken every ten minutes.
