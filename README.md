# OrgBench v1 Preview

**OrgBench benchmarks organizations of AI agents.** It holds the model, the task, the container and the clock fixed and
varies the organization. An organization is layered into departments: a **work department** that solves the task, an
**improvement department** (recursive self-improvement) that edits the organization between tasks, and optional **finance**
and **audit** departments that hold it to a budget and to audit rules. Across them it has roles, shared instruments and a
**rule book**, its bureaucracy, whose standing rules are enforced on every command. A program grades what the organization
hands in; budget and audit verdicts turn the score into a compliant score.

This repository is the v1 Preview that the technical report describes:

- **111 tasks** in four families, adapted from ProgramBench, LoLBench, RoadmapBench and a community library of Lean 4 lemmas,
  each with a part list and admission checks ([task set](#the-task-set));
- **the environment**: complete command-line agents working at the same time on one offline workspace, a command bridge that
  enforces rule books, shared instruments, workspace snapshots, and an improver that can edit the organization between tasks;
- **the protocol tools**: registered comparisons whose arms run at the same time, and the analysis scripts of the report.

The Preview is not a leaderboard. No organization has been run on all 111 tasks yet, and most published comparisons hold one
run per cell. Technical report: *OrgBench: Benchmarking Organizations of AI Agents on Long Engineering and Proof Tasks*
([PDF](https://www.hongyidu.ai/orgbench/OrgBench-v1-preview.pdf); arXiv link to follow). Homepage:
<https://www.hongyidu.ai/orgbench/en/>.

OrgBench is part of the Agentic Sociology research series: *Agentic Sociology: Relations and Institutions for Productive
Agent Systems* (Du and You, 2026, [doi:10.5281/zenodo.24875903](https://doi.org/10.5281/zenodo.24875903)).

中文说明：[README.zh-CN.md](README.zh-CN.md).

## Requirements

- Python 3.12 or later
- Docker (Docker Desktop on Windows and macOS, Docker Engine on Linux)
- Harbor 0.24.0 (installed with the package)
- for members and the improver: Claude Code (`claude`) or Google's Antigravity CLI (`agy`), with your own model access

## Install

```bash
python -m venv .venv
.venv/bin/pip install -e .          # Windows: .venv\Scripts\pip install -e .
```

Commands below run from the repository root; `PY` is that environment's Python.

## Check the setup without a model

```bash
$PY -m orgbench_preview tasks                        # list the bundled toy tasks
$PY -m orgbench_preview check-task tasks/toy-stats   # Harbor oracle and empty runs: expect a score above 0, then 0
$PY scripts/check_exec_cleanup.py                    # member commands leave nothing running in the container (~75 s)
$PY -m unittest discover tests                       # unit tests
```

Add `--dry` to any `run` command to rehearse it with stand-in members: tasks, Harbor and Docker run for real, no model is called.

## The task set

The task content belongs to its sources and is not copied into this repository. `tasksets/preview-v1/` holds the files that
OrgBench adds (part lists, task settings, the Goldbach harness) and, for every file of a source, its official address, a fixed
revision and a SHA-256. A script rebuilds the admitted task folders byte for byte:

```bash
$PY scripts/get_tasks.py --list                          # the 111 tasks, with the single-member scores we measured
$PY scripts/get_tasks.py programbench/mdbook goldbach/*  # some tasks
$PY scripts/get_tasks.py                                 # all of them (about 2 GB) into tasks-preview/
$PY scripts/get_tasks.py --check roadmapbench/*          # compare existing folders with the checksums
```

| Family | Source and license | Tasks | What the organization does | Graded by |
|---|---|---|---|---|
| ProgramBench | arXiv 2605.03546, MIT | 48 | rebuild a program from its executable and manual | hidden behavior tests, share passed |
| LoLBench | arXiv 2609.37143, MIT | 16 | implement a proposal in a large system | new tests, share passed |
| RoadmapBench | arXiv 2605.15846, MIT | 39 | implement the next release, target by target | tests per target, weighted |
| Lemma trees | goldbach-proofs, Apache-2.0 | 8 | prove a tree of dependent lemmas in Lean 4 | Lean checks each lemma |

Container images are pulled by digest when a task first runs (the lemma trees build theirs from the task's Dockerfile). The
task folders contain the hidden tests and the reference solution; Harbor gives neither to the members, and anything that
solves the tasks must not read them. [docs/admission.md](docs/admission.md) lists the nine admission conditions and
[docs/frontier-sources.md](docs/frontier-sources.md) how the sources were chosen and split.

## Run an organization

A team of three Gemini members with the comparison instrument, on one ProgramBench task, 30 minutes:

```bash
$PY -m orgbench_preview run --mode solve --tasks tasks-preview/programbench/mdbook \
    --members 3 --member-cli agy --model gemini-4-hydrogen-high \
    --time-limit 1800 --keep-going --rules strict-compare --snapshot-every 300
```

The same with Claude Code members: leave out `--member-cli agy` and give a Claude model id with `--model`.

What can vary:

- **members**: `--members N`, or a team with roles in the harness (`pipeline.json`);
- **departments**: `--departments finance,audit` with `--budget memory_mb=…,cpu_sec=…,disk_mb=…,gpu_sec=…,tokens=…` and
  `--audit on`; the mode `org-structure` compares the work department alone, with finance, with audit and with both under one
  budget ([docs/organization.md](docs/organization.md));
- **rule books**: `--rules NAME[+NAME]` from `rulebooks/`: `relic-pre` and `relic-post` (a real agent organization's rules
  before and after its reform, translated for coding teams), `relic-pre-guidance` and `relic-pre-gates` (its guidance and its
  enforced rules alone), `tools-first`, `plan-and-compare`, `plan-and-check`, `strict-compare`, `owner-gates`,
  `finance-gates`, `separation-of-duties`. A rule is guidance, a refusal, a requirement that
  something be done first, or a hold until a member or an owner approves; every decision is logged;
- **instruments**: programs the rule books put in the members' container, such as `strict-compare`'s `compare.py`;
- **change over tasks**: the modes `improve`, `joint-keep`, `joint-clear`, `joint-reset` let an improver edit the harness
  repository between attempts; `rule-learning` lets it write rules. [docs/modes.md](docs/modes.md) has every mode and switch,
  [docs/bureaucracy.md](docs/bureaucracy.md) the rule modes (`ladder`, `rule-learning`, `owner-wait`),
  [docs/organization.md](docs/organization.md) the optional finance and audit departments.

Every run writes `runs/<UTC time>-<mode>/` with the configuration, one line per attempt, the harness versions, the member
streams and commands, Harbor's job folders, and a report.

## Registered comparisons

`scripts/run_plan.py` runs a comparison the way the report's protocol asks: a draft with arms, tasks, predictions and a decision
rule is registered with the code's commit before the first run; every block runs all arms on the same task at the same time;
results that exist are never repeated; the model quota is read before each block. `scripts/analyze_arms.py` computes the paired
statistics, `scripts/grade_snapshots.py` and `scripts/grade_program_snapshots.py` the scores over time.

## Model access

- Claude Code members: `--route auto` (the default) uses `ANTHROPIC_BASE_URL` and `ANTHROPIC_AUTH_TOKEN` from
  `~/.claude/settings.json` if they are set, and otherwise the environment; `--route subscription` uses the CLI's own claude.ai
  login. The token is read by the CLI through a helper and is never written to files, logs or containers.
- Gemini members: `--member-cli agy` with an agy model id; `agy usage` shows the remaining quota.
- Every CLI runs with project settings only, so personal hooks and plugins are not loaded. Dollar figures in reports are list
  prices computed from reported usage.

## Known limits

- Runs in the report were made on Windows with Docker Desktop. On Linux the package installs and its unit tests pass; runs
  with models have not been repeated there.
- Harbor 0.24's Docker environment does not enforce `storage_mb`; use `--disk-floor PATH=GiB` to refuse attempts on a full disk.
- Attempts of one run go one at a time; `run_plan.py` runs the arms of a block in parallel.

## Citation

```bibtex
@misc{orgbench2026preview,
  title  = {{OrgBench}: Benchmarking Organizations of {AI} Agents on Long Engineering and Proof Tasks},
  author = {Du, Hongyi},
  year   = {2026},
  note   = {Technical Report, v1 Preview},
  url    = {https://github.com/Hongyi-Du/orgbench-v1-preview}
}
```

## License

The code is under the MIT License ([LICENSE](LICENSE)). The tasks keep the licenses of their sources, and the projects inside
them keep their own; see [NOTICE](NOTICE).
