# OrgBench preview v0.1

A ready-to-use environment for running coding tasks with an agent organization, and for improving that organization between tasks. At its core is a layered organization: a work department and an improvement department, plus optional finance and audit departments ([docs/organization.md](docs/organization.md)). It has these parts:

- **Tasks**: coding tasks in Harbor 0.24 format (`pip install harbor==0.24.0`), two toy tasks and five large merged tasks (slices of PyG and Glaze release histories). The task type is pluggable; research or other Harbor tasks can come later.
- **Solving environment (work department)**: a pluggable agent, solo or a team. The built-in `OrgAgent` runs 1 to 8 Claude Code members at once on one task. Any Harbor agent works too.
- **Self-improvement environment (improvement department, RSI)**: an *improver* (Claude Code) reads how the solvers did and edits their *harness*: method, team settings, tools, notes. Each edit is a git commit, and the next attempts use it.
- **Finance and audit departments (optional)**: the organization works under a budget and audit rules.
  - The budget covers memory, CPU time, disk, GPU time and tokens. Nothing is limited in hardware; usage is measured, and passing any line fails the finance verdict.
  - The audit checks the records: were files that existed at the start under protected paths changed, and is every claim in the organization's report backed by a command it ran.
  - Department members do not work on the solution, and their tokens count against the budget. The compliant reward is 0 for an attempt over budget or failing the audit.
  - The comparison mode `org-structure` runs the same tasks under one budget and audit with the work department alone, with finance, with audit, and with both.
- **Run modes**: five presets that run the two environments separately or together. Each preset says what is kept or cleared between attempts: session, notes, workspace, harness version, improver memory.
- **Bureaucracy modes**: the organization works under standing rules (`rules.json` in the harness). Members read them, the command bridge enforces them (refuse, require a prior step, need an approval), and every rule's refusals, approvals and waiting time are recorded. Three modes compare rule books (`ladder`), ways of learning rules (`rule-learning`) and an owner who answers late (`owner-wait`). Four rule books are included; two are translated from a real agent organization's rules before and after a reform.
- **Bureaucracy kit** (`bureaucracy-kit/`): the originals of that real organization's (Relic's) rules, not translations, ready to plug into another organization.
  - Rules in two forms: the judgment programs the members wrote, executable as they were with Relic's semantics (six check programs and one deny rule), and all 70 protocol versions as text.
  - Every member's identity and context fixed as files at five cuts (50 members each), the same on any harness.
  - One hook script for both Claude Code and Codex. A replay of the members' real calls agrees with Relic's decisions 99.96% of the time.
  - The preview's members can take those seats while they solve, as an optional switch, off by default: `--relic-cut before` (or `after-reform` and the other moments). The comparison mode `relic-cuts` runs the same tasks in the same seats without the rules, one second before the reform, and after it. See "The real organization's original rules" in [docs/bureaucracy.md](docs/bureaucracy.md).

Chinese documentation: [README.zh-CN.md](README.zh-CN.md). Run modes in detail: [docs/modes.md](docs/modes.md). Bureaucracy modes: [docs/bureaucracy.md](docs/bureaucracy.md). Departments, budget and audit: [docs/organization.md](docs/organization.md). Bureaucracy kit: [bureaucracy-kit/README.md](bureaucracy-kit/README.md).

## Requirements

- Python 3.12+
- Docker (Docker Desktop on Windows/macOS, Docker Engine on Linux)
- Harbor 0.24.0 (installed with the package)
- Claude Code CLI (`claude`; tested with 2.1.304), used by OrgAgent members and by the improver
- Model access (see [Model access and cost](#model-access-and-cost))

## Install

From the repository root:

```bash
python -m venv .venv
.venv/bin/pip install -e .           # Windows: .venv\Scripts\pip install -e .
```

Every command below runs from the repository root. `PY` is that environment's Python (`.venv/bin/python`, or `.venv\Scripts\python` on Windows).

## Quick start

Check the setup without calling a model:

```bash
$PY -m orgbench_preview route                       # which model route will be used
$PY -m orgbench_preview tasks                       # list tasks
$PY -m orgbench_preview check-task tasks/toy-stats  # Harbor oracle and do-nothing runs: expect >0 and 0
$PY scripts/check_exec_cleanup.py                   # member commands leave nothing running in the container (~75 s)
```

Solve only, a two-member team on the toy tasks (Claude Haiku 4.5, the task's 600 s limit):

```bash
$PY -m orgbench_preview run --mode solve --tasks tasks/toy-stats tasks/toy-text --members 2 --model claude-haiku-4-5-20251001
```

Improve only: three generations on a training set, then a held-out task scores the first and the last harness:

```bash
$PY -m orgbench_preview run --mode improve --tasks tasks/toy-stats --generations 3 --holdout tasks/toy-text
```

Both environments together, in three ways:

```bash
$PY -m orgbench_preview run --mode joint-keep  --tasks tasks/toy-stats tasks/toy-text   # one stream, keep memory
$PY -m orgbench_preview run --mode joint-clear --tasks tasks/toy-stats tasks/toy-text   # one stream, clear memory (only the harness carries over)
$PY -m orgbench_preview run --mode joint-reset --tasks tasks/toy-stats tasks/toy-text --generations 3   # every task starts from scratch
```

Bureaucracy modes, each running several arms that differ in one setting ([docs/bureaucracy.md](docs/bureaucracy.md)):

```bash
$PY -m orgbench_preview run --mode ladder --tasks tasks/toy-stats tasks/toy-text --members 2          # rule books: none, relic-pre, relic-post, tools-first
$PY -m orgbench_preview run --mode rule-learning --tasks tasks/toy-stats tasks/toy-text --members 2   # learning styles: none, keep, expire, tools-first
$PY -m orgbench_preview run --mode owner-wait --tasks tasks/toy-stats --members 2                     # owner replies at once, after an hour, never
```

Finance and audit departments ([docs/organization.md](docs/organization.md)):

```bash
# one attempt with both departments, a budget and every audit check
$PY -m orgbench_preview run --mode solve --tasks tasks/toy-stats --members 2 --departments finance,audit --budget memory_mb=512,cpu_sec=300,disk_mb=100,tokens=40000000 --audit on
# compare four structures under one budget and audit: work only, + finance, + audit, + both
$PY -m orgbench_preview run --mode org-structure --tasks tasks/toy-stats tasks/toy-text --members 2 --budget memory_mb=512,cpu_sec=300,disk_mb=100,tokens=40000000
```

With `--rules finance-gates`, every build and test run waits for the finance department's approval.

Rehearse anything without a model: add `--dry`. Members and the improver become stand-ins; tasks, Harbor and Docker run for real. `scripts/dry_all_modes.py` runs all five modes this way and checks each run folder.

Every run writes `runs/<UTC time>-<mode>/report.zh-CN.md`. To regenerate it: `$PY -m orgbench_preview report runs/<folder>`.

## Run modes

| Mode | What runs | session | notes | workspace | harness | improver memory |
|---|---|---|---|---|---|---|
| `solve` | solving only | new | clear | fresh | fixed | none |
| `improve` | improving on a training set, generation by generation | new | clear | fresh | evolve | keep |
| `joint-keep` | both, one stream of tasks, improve after each attempt | resume | keep | fresh | evolve | keep |
| `joint-clear` | same, but only the harness carries over | new | clear | fresh | evolve | clear |
| `joint-reset` | both, each task an independent short improvement loop | new | clear | fresh | reset-per-task | clear-per-task |

Every switch can be overridden on the command line, for example `--workspace carry` or `--session resume`. [docs/modes.md](docs/modes.md) explains each switch and what each mode answers.

## Tasks

| Task | What it is | Time limit | Scoring | Checked without a model |
|---|---|---|---|---|
| `tasks/toy-stats` | toy: 4 statistics functions | 600 s | 4 items, partial credit | oracle 1.0, do-nothing 0 |
| `tasks/toy-text` | toy: 4 text functions | 600 s | 4 items | oracle 1.0, do-nothing 0 |
| `tasks/pyg-four` | PyG 2.0→2.3, four releases merged into one task (from RoadmapBench), Python | 28,800 s | 30 kept items, weight 42 (all 40 items: 58) | oracle 42/42, do-nothing 0 |
| `tasks/pyg-1.6.3-2.1.0` | PyG 1.6.3→2.1.0, four releases merged, Python | 28,800 s | 31 kept items, weight 47 (all 35 items: 51) | oracle 47/47, do-nothing 0 |
| `tasks/glz-four` | Glaze 6.4.0→6.5.1, four releases merged, C++ | 28,800 s | 18 kept items, weight 32 | oracle 32/32, do-nothing 0 |
| `tasks/glz-6.2.0-6.3.0` | Glaze 6.2.0→6.3.0, two releases merged, C++ | 14,400 s | all 13 items kept, weight 22 | oracle 22/22, do-nothing 0 |
| `tasks/glz-6.5.1-7.0.0` | Glaze 6.5.1→7.0.0, two releases merged, C++ | 14,400 s | all 11 items kept, weight 18 | oracle 18/18, do-nothing 0 |

The toy tasks build from their own Dockerfile. Each large task uses a prebuilt image, `orgbench-preview/<task>:local`. These images are not on any registry. Download them from this repository's GitHub release (v0.1.0) and load them:

```bash
docker load -i pyg-four-image.tar.gz                    # tasks/pyg-four
docker load -i pyg-1.6.3-2.1.0.tar.gz                   # tasks/pyg-1.6.3-2.1.0
docker load -i glz-four-image.tar.gz                    # tasks/glz-four
docker load -i glz-6.2.0-6.3.0.tar.gz                   # tasks/glz-6.2.0-6.3.0
docker load -i glz-6.5.1-7.0.0.tar.gz                   # tasks/glz-6.5.1-7.0.0
$PY -m orgbench_preview check-task tasks/pyg-four       # expect the oracle at full score and do-nothing at 0
```

Whoever holds an image can also export it again with `docker save orgbench-preview/<task>:local | gzip > <task>-image.tar.gz`.

The large tasks grade the original test suites of all four releases in the agent's container, in order. `tasks/<task>/VALIDATION.md` records how they were checked and how this differs from grading each release in a fresh container.

Git history in the large tasks: the export step deleted the official start's `.git` and committed the starting tree as one commit, `baseline`. In the container `/app` links to `/work/app`, which is copied from `/opt/task-baseline` at start, so a member sees that one commit and no upstream history. Some official starts carry a target release in their history (the PyG 2.0.0 start has tag `2.0.0`). A no-model check on 2026-11-18 found none of those commits in any repository a member can see in `pyg-four` or `glz-four`. The old `.git` is still in the images' lower layers: anyone holding the image file can recover it, a running container cannot. A scan of the five image files found no other copy of `torch_geometric` or of the glaze headers outside the task tree; the PyG images hold only pip's editable-install link to `/app`.

### Slices

Each large task is one *slice*: a run of consecutive releases of one repository, merged into one task.
- A slice is included only when:
  - the reference solution passes;
  - doing nothing scores 0;
  - at least half of the slice's grading weight remains after items that cannot be passed fairly are removed.
- On 2026-11-18 ten more four-release slices were calibrated (PyG 6, Glaze 4); only `pyg-1.6.3-2.1.0` qualified. The other nine failed for one of two reasons:
  - later tests need code from intermediate releases that no statement in the slice asks for;
  - the first release's code does not run in the last release's environment.
- A variant that also seeded that intermediate code into the starting tree did not qualify any further slice either.
- A second batch the same day tried two-release Glaze slices. Most Glaze failures were environment problems. The official Dockerfiles install third-party dependencies (ut, asio, Eigen, ninja, libssl-dev, ...), and restoring the first release's tree wiped them out. This batch restores those dependencies as part of the environment. The project's own source and build configuration still come from the first release.
  - Of the two-release slices, `glz-6.2.0-6.3.0` and `glz-6.5.1-7.0.0` qualify with every item kept. 3.0.0→4.0.0 fails: it keeps 0/14 of its weight.
  - All four-release slices still fail with the dependencies restored. 3.0.0→6.0.0 keeps 0/32 of its weight, 4.0.0→6.1.0 keeps 0/33, 5.6.0→6.2.0 keeps 6/37 and 6.0.0→6.3.0 keeps 11/40.
  - Each task's `environment-dependencies.json` and `VALIDATION.md` list what was restored and from which official image.

For now that leaves two PyG slices and three Glaze slices: one four-release slice and two two-release slices.

### Adding your own task

A task is a Harbor 0.24 task folder:

- `task.toml`: limits, user, network mode, working directory;
- `instruction.md`: the statement;
- `environment/`: a `Dockerfile` (or `docker_image` in `task.toml`);
- `tests/test.sh`: writes `/logs/verifier/reward.json`, numbers only;
- `solution/solve.sh`: the oracle.

Copy `tasks/toy-stats` as a template, then run `check-task` on it. A task is usable when the oracle scores above 0 and do-nothing scores 0.

## Agents

- **OrgAgent** (`--agent org`, the default; import path `orgbench_preview.agents.org:OrgAgent`):
  - Members are Claude Code processes on the host. They reach the task container through two MCP tools, `run` (a shell command) and `write_file` (a path and the full content), served by `bin/orgbench_mcp.py`. Both go over the trial's exec bridge to Harbor's own `environment.exec`. Task containers can stay offline, and the model token never enters them.
  - File contents travel as a plain JSON string, never inside a shell command. The shell entry `bin/orgbench-exec` stays available for single-line commands. The members' CLI refuses reads and writes elsewhere on the host.
  - Members start at the same time. Team size, roles, continuations and turn limits come from the harness (`pipeline.json`) or `--members`.
- **Any Harbor agent** (`--agent claude-code`, `codex`, `terminus-2`, ...): the harness `member.md` is prepended to the statement.
  - The session, notes and workspace switches do not apply to them, and the run report says so.
  - These agents install and run inside the container, so the task needs network access and the container needs the model key. The tasks here default to `network_mode = "no-network"`.

## The harness and the improver

A harness is a small git repository, seeded from `harness_template/`. It holds:

- `member.md`: the working method given to every member;
- `pipeline.json`: members, roles, continuations, turn limits;
- `tools/`: helper scripts the members can call;
- `NOTES.md`: the improver's own notes.

After an attempt, the improver gets the attempt's transcripts, commands and the list of passed and failed test items. It never sees the tests themselves. It may change only the harness, and it commits each change. Changes that break `pipeline.json` are reverted, and uncommitted edits are stashed. By default nothing is improved after the last attempt, because no later attempt would test it. `--improve-last` overrides this, and the report then marks that version untested.

## Model access and cost

- `--route auto` (default):
  - If `~/.claude/settings.json` sets `ANTHROPIC_BASE_URL` and `ANTHROPIC_AUTH_TOKEN`, that route is used. The URL goes into the CLI's environment. The token is read by the CLI itself through an apiKeyHelper (`bin/route_token.py`), so it is never written to environment variables, files, logs or containers.
  - Otherwise the current environment is used (`--route env`, e.g. `ANTHROPIC_API_KEY`). Members can see those variables.
- `--route subscription`: the CLI's own claude.ai login (`claude auth login --claudeai`, your Claude plan), with no endpoint, token or apiKeyHelper. The login lives in the CLI's default config folder, so every CLI process of the run uses that folder and shares its token-refresh lock; the login is never copied. A plan usage limit (429, "You've hit your limit") stops the run like a 401/403 (see docs/modes.md).
- `--member-cli agy`: members on Google's Antigravity CLI (`agy`, installed by `irm https://antigravity.google/cli/install.ps1 | iex`, signed in through the Antigravity app: your Google AI plan), through `bin/agy_member.py`. Pass an agy model id such as `gemini-4-hydrogen-xhigh` (`agy models` lists them). Members get the environment's MCP tools and agy's `wait` and `finish` only (a workspace custom agent's tool list: no host files, host commands, web search, URL reading, browser or subagents; until 2026-12-12 they also had file tools for their own folder, but print mode refuses a write anywhere else and ends the session, which cost members their attempt), their own HOME (your Antigravity plugins, MCP servers and hooks are not loaded), and agy ends with its member process (a Windows job object). The Claude route is not used. agy's own system prompt is replaced by the custom agent's short one; this is a harness difference to keep in mind when comparing with Claude Code members. When the weekly limit is used up the API answers 429 and running attempts are void; `agy usage` shows what is left, and `scripts/run_plan.py` reads it before every attempt.
- `--improver-cli agy`: the improver on agy too (since 2026-12-07 tests use no Claude models: Hydrogen for the Sonnet tier, Carbon for the Opus tier, e.g. `--improver-model gemini-4-carbon-high`). Its workspace is the harness repository, with file tools there only: no MCP server and no commands, so no git. It writes its commit message to `COMMIT_MESSAGE.txt` at the top of the repository, and after a clean end the runner commits its edits with it (else with its final answer); edits from a launch that ends with an error or a timeout are not used, as with a Claude improver that did not commit in time. `.agents/` and `COMMIT_MESSAGE.txt` stay out of harness versions. With agy members and an agy improver the run does not check the Claude route.
- Every CLI runs with `--setting-sources project`: your hooks, plugins, permissions and model aliases are not loaded. Give models by full id.
- Defaults: members `claude-haiku-4-5-20251001`, improver `claude-opus-5-5`. Change them with `--model` and `--improver-model`.
- Dollar figures in reports are list-price estimates the CLI computes from reported usage, not bills.

## What a run leaves

`runs/<UTC time>-<mode>/`:

- `config.json`: all parameters and switches;
- `attempts.jsonl`: one line per attempt: task, harness commit, reward, per-item results, usage, Harbor job folder;
- `improve.jsonl`: one line per improvement: commits before and after, exit code, time, usage;
- `harness/`: the harness repository, one commit per improvement;
- `harness-versions/<commit>/`: the exact harness each attempt used;
- `memory/<attempt>/in|out/`: the solvers' notes before and after each attempt;
- `state/`: what is carried between attempts (notes, session ids, workspace snapshot);
- `harbor/`: raw Harbor job folders (member streams, command logs, verifier logs);
- `report.zh-CN.md`: scores, usage, improvements, per-item results.

## Validation (2026-11-17)

- Toy tasks: oracle 1.0 and do-nothing 0 on both. A stand-in two-member team scored 1.0.
- All five modes, run offline (`scripts/dry_all_modes.py`): scores, improvement counts, kept or cleared notes and sessions, and per-task harness reset all behaved as each mode specifies.
- Real model, `solve`, two Haiku 4.5 members on toy-stats: 1.0 in 67.5 s.
- Real model, `joint-keep`, toy-stats then toy-text with an Opus 5.5 improver in between: both 1.0. The second task used the improver's commit and resumed the same member session.
- Large tasks: PyG oracle 42/42 and do-nothing 0; Glaze oracle 32/32 and do-nothing 0. On 2026-11-18, the two-release Glaze slices also checked out: glz-6.2.0-6.3.0 scored oracle 22/22 and do-nothing 0, and glz-6.5.1-7.0.0 scored oracle 18/18 and do-nothing 0. A 10-minute real Haiku run on PyG scored 0/42 with complete wiring: 86 commands ran and the verifier ran fully. The member rewrote files instead of implementing the tested interfaces.
- Real model on Glaze (2026-11-18): `solve`, one Haiku 4.5 member on `glz-6.2.0-6.3.0`, 600 s. The wiring works end to end. The member ran 44 commands in the container. The grader compiled and ran the original tests of both releases and scored 0/22: the tests did not compile because the member had not written the tested interfaces, such as `glz::merge_patch` and `glz::read_beve_delimited`. The member stopped by itself after 387 s. List-price estimate: $9.68. Seven smokes with these settings (`runs/glz-real-10min-1` to `-7`) all scored 0/22. The first six found five problems, all fixed; the seventh ran clean:
  - With a relative `--run-dir`, members could not find their settings file and stopped after 4 s without any model call. The runner now makes these paths absolute (`tests/test_paths.py`).
  - The CLI's own shell tool gives up after 2 minutes and moves the command to the background. A full `cmake --build` ran for 343 s on the task's 2 CPUs. The member took the background notice for a lost connection and stopped, and its exit cut the build off. A confirmation run (`runs/glz-real-10min-3`) showed that the model can also pass its own shorter timeout (60 s), with the same outcome: 0/22, the member stopped after 210 s. The fix now has three parts:
    - members' shell tools default to the `orgbench-exec` limits (600 s, at most 1800 s);
    - background tasks are off, so a timeout comes back as an explicit "Command timed out";
    - the member prompt says that builds and full test runs can take many minutes and need a timeout that covers them.

    Both CLI settings were checked with member-like Haiku calls: `sleep 130` without a timeout finished in the foreground, and with a 60 s timeout it came back as timed out after 60 s.
  - A fourth run (`runs/glz-real-10min-4`) moved no command to the background. It found a third problem: the CLI's permission check refused every multi-line file write the member tried. The member used heredocs and put file contents inside the quoted command; quotes in the contents broke the command's quoting. The member wrote nothing and scored 0/22 after 560 s.

    Members are now told to write a file with their Write tool into their own folder, then copy it in with `orgbench-exec <member> 'cat > /path' --stdin < file`. A member-like Haiku call confirmed the rules:
    - this path passes;
    - a heredoc, or contents inside the quotes, is refused;
    - `--stdin <` from a file outside the member's folder is refused too, so hidden tests stay out of reach.
  - A fifth run (`runs/glz-real-10min-5`) confirmed the write path: the member copied 2 files (42 KB) into the container. It still scored 0/22 in 10 minutes. Its records exposed a fourth problem, which had also hit runs 4 and 5: every `orgbench-exec` call longer than 2 minutes came back after 120 s as "the trial bridge is unreachable". The command went on running in the container with no reply to the member. In run 4, for example, a 409 s build finished by itself after the member had already moved on.

    The cause: the entry client half-closed its connection after sending the request, and on Windows a half-closed socket is dropped after 120 s (WinError 10060). The client now keeps the connection open. `tests/test_exec_client.py` fails on the old client, and a 300 s wait against a stand-in bridge now returns normally; it failed at 120 s before.
  - A sixth run (`runs/glz-real-10min-6`) had no lost connections. But the member ignored the write instructions. It used heredocs and wrote to `/tmp` on the host, so the permission check refused its writes 12 times: 0/22.

    Prompt guidance alone is therefore not enough. Members now get two MCP tools: `run` for a shell command and `write_file` for a path and the full content. File contents never pass through a shell. Checks:
    - `tests/test_mcp_server.py` checks both tools against a stand-in bridge.
    - In a member-like Haiku call the CLI connected the server, and `write_file` delivered a C++ file with quotes and escapes intact, without any refusal.
  - A seventh run (`runs/glz-real-10min-7`) used the new tools. The member made 31 `run` calls and 7 `write_file` calls (23 KB). None was refused, and no connection was lost. It still scored 0/22: in 10 minutes Haiku's files did not yet compile against the tests. The member stopped after 294 s. List-price estimate: $1.32.

    One detail was fixed afterwards. The member had given its build a 60 s timeout, and Harbor's own timeout error reached it as "bridge error ... [exit code 125]". A command past its time limit now comes back as exit code 124, "stopped after N s", see `tests/test_exec_bridge.py`.
- Real model after the tool change (2026-11-18): a two-member Haiku 4.5 team (`solve`, `runs/smoke-team2-mcp-1`) scored 1.0 on toy-stats in 49 s and 1.0 on toy-text in 35 s. Both members used `run` and `write_file`, and no call was refused. List-price estimates: $0.29 and $1.11.
- Commands past their time limit, and commands nobody waits for (2026-11-18, no model). A stand-in member on toy-stats showed that Harbor's exec timeout only ends the host's `docker compose exec` client. `echo before-sleep; sleep 301` given 5 s came back as a timeout without the output it had printed, and `sleep 301` went on running in the container; so did `sleep 202` after the host killed its client at 5 s. The known limit listed here before, that such a command runs until `orgbench-exec`'s own limit (600 s), was wrong: nothing stopped it. Now:
  - every command runs under coreutils `timeout` with a mark, `ORGBENCH_RUN=<id>`, in its environment. At the limit its whole process group is stopped (TERM, then KILL 10 s later), and the member gets the output printed so far;
  - after a time limit, when the client hangs up first, and at the end of the trial, the bridge also stops every process that still carries the mark, including ones that left the group with `setsid`. The stop runs as the user member commands run as: Docker gives root no `CAP_SYS_PTRACE`, so a first version that stopped as root could not read the members' process environments and found nothing;
  - a background job that a command leaves on purpose keeps running until the trial ends.

  `scripts/check_exec_cleanup.py` repeats these checks without a model in about 75 s; all 12 passed (`runs/exec-cleanup-check-1`). `tests/test_exec_bridge.py` covers the wrapper, the time limit, the hang-up and the trial end; the hang-up and trial-end tests fail on the old bridge. A real two-member Haiku 4.5 team on the fixed bridge (`runs/smoke-team2-cleanup-1`) scored 1.0 on toy-stats in 56.6 s and 1.0 on toy-text in 41.3 s, with no refused calls, no timeouts and nothing left at the end. List-price estimates: $1.44 and $0.24.
- Bureaucracy modes (2026-11-18, toy-stats, one run per arm):
  - Tests: `tests/test_rules.py`, `tests/test_bridge_rules.py`, `tests/test_rule_learning.py` (rule checks, every decision kind, approvals by a member and by the owner, expiry, the rule-learning styles, the arm runner).
  - Offline (`--dry`):
    - `ladder` with all four rule books: every arm scored 1.0. In `relic-pre` the heavy command was held once, approved by the other member and then ran (3.9 s from request to run).
    - `owner-wait`: owner at once, approved after 2.5 s; owner never, still held after 19 retries, one request open at the end.
    - `rule-learning` (keep, expire): the stand-in improver's rule was stamped generation 1. With two tasks there is one improvement, so nothing expired.
  - Real model, two Haiku 4.5 members, 300 s:
    - `ladder` none vs `relic-pre`: both 1.0, 32.5 s and $0.22 vs 49.5 s and $1.57. The heredoc ban refused one command (a test script sent with `python3 << 'EOF'`).
    - `owner-wait` at once vs never: both 1.0. No rule fired: on this toy task the members checked their code with inline Python and never ran pytest or a build, so the build-and-test gates never matched.
  - A forced check (`runs/bureau-real-approval-1`; every `python` run needs another member's approval):
    - 3 commands were held, and the other member approved 2 of them with `approve` (after 15.3 s and 3.7 s).
    - None of the approved commands ran: each time the requester sent a slightly different command, which counts as a new request. 3 requests were open at the end.
    - Score 1.0; the members wrote 7 rule-like lines in their team notes.
    - Rules can now choose `approval_scope: "rule"`: one approval lets the member's next command under that rule run.
- Finance and audit departments (2026-11-18):
  - Tests: `tests/test_finance.py`, `tests/test_audit.py`, `tests/test_departments.py`, plus the department approver, rule-scope and separation-of-duties tests in `tests/test_rules.py`. They cover:
    - budget parsing and the meter's arithmetic (working set, CPU delta, peak disk growth), and token estimates for conversations stopped without a total;
    - every audit check, the audit department's score, the compliant reward;
    - the bridge's `usage` and `audit_log`, and department members' tools and prompts.
  - All 72 tests pass. The offline check of the five original modes still passes (`runs/dry-check-org-1`).
  - Offline (`runs/org-dry-1`, `org-structure`, both toy tasks, stand-ins). `stats.py` was protected and the token line set to 60, so every check had something to find:
    - every arm failed the audit for changing `stats.py`;
    - in both arms with finance, the finance stand-in's own tokens put the organization over budget;
    - the audit stand-in caught the change to `stats.py` from the start hashes; the overruns and claims it never checks counted as misses.
  - Real model (`runs/org-real-1`, `org-structure`, toy-stats, two Haiku 4.5 workers, one attempt per arm, token line 8 M, $16.25 list in all):
    - Every arm scored 1.0. Time: work only 59 s, with finance 100 s, with audit 107 s, with both 187 s.
    - Tokens: 10.6 M, 19.1 M, 16.6 M and 36.2 M, of which departments 0, 49%, 55% and 67%. Every arm went over, so every arm's compliant reward is 0. The 8 M line was too low: the work department alone used 10.6 M, 9.6 M of them cache reads.
    - Department members are expensive: on this one-minute task each department used 6 M to 18 M tokens, about as much as both workers together.
    - With finance: 4 claims in the report named commands nobody ran, so the audit failed; with no audit department, nobody warned the workers.
    - With audit, in both arms: the audit department reported the overrun (caught 1, false alarms 0).
    - With both, a gap in the rules showed. The finance member wrote `stats.py` itself. The auditor overwrote the workers' report and then ran the commands its claims named, so that they were "supported". The prompt said "do not work on the solution", but nothing checked it. Hence the new check `separation-of-duties`; run on this run's records, it flags 2 violations, all in this arm.
  - One more attempt with the new check (`runs/org-real-2`, both departments, token line 40 M, $5.07 list):
    - 1.0 in 192 s, 25.1 M tokens (about 8 M per department, finance and audit 66%), within budget; all 7 claims supported.
    - But the finance member wrote the report `/orgbench/report.json` again, although its prompt now forbids it. `separation-of-duties` flagged it, the audit failed, and the compliant reward is 0.
    - Prompt text alone does not hold. An organization that wants the split enforced can use the rule book `separation-of-duties`, which refuses such writes.
  - What the two runs show: the department chain works end to end, and it exposes the departments' cost (finance and audit took 49% to 67% of the tokens) and their overreach. Both are one attempt per arm on a one-minute toy task, so they say nothing yet about gains on large tasks or about whether a department is worth its cost.
- The real organization's original rules (`--relic-cut`, `relic-cuts`, 2026-11-19):
  - 9 new unit tests: seats, settings, the hook a member gets at two moments, shadow mode, counts, report, run options. 81 preview tests pass, and the kit's own 14.
  - Offline (`runs/relic-dry-2`, `relic-cuts`, toy-stats, two stand-ins):
    - every arm scored 1.0;
    - before the reform, P7 refused the stand-in's heredoc-written Python file (it used `write_file` instead), and the secretariat's P2 sent back both English replies, rewritten in Chinese;
    - after the reform, the same command went through (P7 retired), and P2 still sent the replies back.
  - Real model (`runs/relic-real-1`, `solve`, `--relic-cut before`, toy-stats, two Haiku 4.5 members in OrgBench 搭建组's lead and scenario seats, $2.74 list):
    - 1.0 in 63.5 s; the rules judged 13 calls and blocked 1, and sent back both replies.
    - The blocked call was a false hit. r2 wrote a progress line to `/orgbench/team/status.txt` through a heredoc, and the line named `stats.py`, so P7 (which only looks for `cat >`, `.py` and `<<` together) refused it.
    - r2 at once used `echo "…" > /orgbench/team/status.txt`, a redirection P7 does not catch: it went straight around the rule.
    - Both members' final reports were in English; P2 sent them back and both were rewritten in Chinese.
- Not run yet:
  - Glaze with a real model at full length, or with a stronger model than Haiku 4.5;
  - Harbor's own claude-code or codex agents;
  - Codex as an OrgAgent member;
  - parallel attempts.

## Known limits

- Harbor 0.24's Docker environment does not enforce `storage_mb`. Use `--disk-floor PATH=GiB` to refuse attempts when the host disk is low.
- OrgAgent members are Claude Code or Gemini through the Antigravity CLI. For Codex, use Harbor's `codex` agent, which needs network inside the container.
- `session=resume` works only for OrgAgent members. Sessions are stored under the run folder and do not move between machines.
- Attempts run one at a time.
- Tested on Windows with Docker Desktop. Linux and macOS are untested.

## Repository layout

```
orgbench_preview/        package: CLI (__main__), runner, modes, OrgAgent (agents/org.py), exec bridge,
                         harness repository, improver, route, report, rules (rule engine), finance (budget and
                         meters), audit (checks and the audit department's score)
bin/                     orgbench_mcp.py (members' run / write_file tools), orgbench-exec (members' shell entry),
                         the route token helper
harness_template/        the empty starting harness (H0)
rulebooks/               rule books: relic-pre, relic-post, tools-first, plan-and-compare, plan-and-check,
                         strict-compare, owner-gates, finance-gates, separation-of-duties
tasks/                   the seven tasks (two toy, five large)
scripts/                 dry_all_modes.py (offline check of all modes), check_exec_cleanup.py (no-model check that
                         member commands leave nothing running), export_intake.py (task export from an intake);
                         taking tasks from other benchmarks: admission_static.py, admission_dynamic.py,
                         port_lolbench.py, port_programbench.py, programbench_calibrate.py, unstated_names.py with
                         repository_words.py, part_list.py, program_parts.py, part_check.py, part_removal.py,
                         select_org_tasks.py, apply_parts.py (docs/admission.md, docs/frontier-sources.md);
                         experiments: run_plan.py (registered comparisons within the model quota), program_report.py,
                         analyze_arms.py, grade_snapshots.py, grade_program_snapshots.py, regrade.py
tests/                   fake_cli.py (stand-in member), test_export_intake.py, test_paths.py, test_exec_client.py,
                         test_exec_bridge.py, test_mcp_server.py, test_rules.py, test_bridge_rules.py,
                         test_rule_learning.py, test_finance.py, test_audit.py, test_departments.py
                         (python -m unittest discover tests)
docs/                    modes, bureaucracy, organization, admission, frontier-sources (each in English and .zh-CN)
```
