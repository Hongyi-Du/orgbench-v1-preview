# Run modes (OrgBench preview v0.1)

Chinese version: [modes.zh-CN.md](modes.zh-CN.md).

## The two environments

- **Solve**: an organization writes code on a task and is scored by the task's own grader. The organization can be one member or a team. The run configuration sets the agent, the number of members and the working method.
- **Improve**: an *improver* reads the solving results, edits the solvers' harness and hands it back to the solving environment for testing. The harness is a git repository with four parts:
  - `member.md`: the working method;
  - `pipeline.json`: members, roles, continuations and their prompts, turn limits;
  - `tools/`: small tools for the solvers;
  - `NOTES.md`: the improver's own notes.

## Five state switches: what survives between two attempts

| Switch | What it covers | Values |
|---|---|---|
| `session` | each member's conversation | `new`: a new conversation each attempt; `resume`: the next attempt continues the previous conversation |
| `notes` | `/orgbench/memory/` in the container, put in before an attempt and taken out after | `clear`: emptied each attempt and not mentioned in the statement; `keep`: carried along, and the statement tells members to read and write it |
| `workspace` | the code in the working directory (usually `/app`) | `fresh`: every attempt starts from the task's official starting point; `carry`: the next attempt on the same task continues from the previous code. A different task always starts from its own official starting point |
| `harness` | the `member.md`, `pipeline.json` and `tools/` the solvers get | `fixed`; `evolve`: kept across tasks and edited along the way; `reset-per-task`: every task starts from H0 |
| `improver_memory` | the improver's `NOTES.md` and its conversation | `none`: no improver; `keep`: always kept; `clear`: cleared before every improvement; `clear-per-task`: kept within a task, cleared when the task changes |

## Five modes: presets of these switches

| Mode | Environments | session | notes | workspace | harness | improver_memory | When the harness changes |
|---|---|---|---|---|---|---|---|
| `solve` | solve only | new | clear | fresh | fixed | none | never |
| `improve` | improve only | new | clear | fresh | evolve | keep | after each generation has finished the training set |
| `joint-keep` (one stream, keep memory) | both, tasks in order | resume | keep | fresh | evolve | keep | after every attempt |
| `joint-clear` (one stream, clear memory) | both | new | clear | fresh | evolve | clear | after every attempt |
| `joint-reset` (every task from scratch) | both | new | clear | fresh | reset-per-task | clear-per-task | after every attempt within a task |

Every switch can be overridden on the command line, for example `--workspace carry` or `--session resume`.

`workspace=carry` carries the code as it was before grading:
- After the members stop and before Harbor starts the verifier, OrgAgent packs the working directory.
- Graders may put files into the working directory. For example, Glaze 6.5.1's original `test.sh` copies hidden tests into `/app/tests/benchmark_test`. Those files are not in the carried package.
- `/app` after grading must not be carried directly.

- **No improvement after the last attempt by default.** A version made then would have no task left to test it. Add `--improve-last` to make one anyway, and the report marks it untested.
- **Other agents.** Harbor's own agents (claude-code, codex, terminus-2, ...) work too, and the harness `member.md` is prepended to their statement. The session, notes and workspace switches and the pipeline settings apply only to OrgAgent, and the run report says when they did not apply.

What each mode answers:

- **`solve`**: how much a fixed agent setup scores. Use it to compare agents, or a solo member against a team.
- **`improve`**: whether the improver can raise the score on a fixed training set. With `--holdout`, other tasks score the first and the final harness, which shows whether the changes transfer.
- **`joint-keep`**: a system that keeps working through a stream of tasks while both the improver and the solvers accumulate. This is the closest setting to an organization learning on the job.
- **`joint-clear`**: like `joint-keep`, but only the harness survives between tasks. Comparing the two shows what sessions and notes add by themselves.
- **`joint-reset`**: every task is an independent small improvement loop, and nothing carries between tasks. This is the control for the two continuous modes: what they gain over it is the effect of learning across tasks.

## Bureaucracy modes

Three more modes run one of the modes above several times ("arms") that differ in a single setting about standing rules: `ladder` (which rule book the organization starts with, on `solve`), `rule-learning` (how the improver may learn rules, on `joint-clear`) and `owner-wait` (how late an owner answers approval requests, on `solve`). The harness gets an optional `rules.json`; rules are shown to members and enforced on their commands, and every rule's refusals, approvals and waiting time are recorded. See [bureaucracy.md](bureaucracy.md).

`org-structure` runs `solve` in four arms: the work department alone, with a finance department, with an audit department, and with both, all under one budget (`--budget` is required) with every audit check on. Any mode can also switch on departments, a budget and audit checks with `--departments`, `--budget` and `--audit`. See [organization.md](organization.md).

`done-owner` runs `solve` in two arms: without and with one worker who owns "done" (`--done-owner first`, or r1..). The owner writes `/orgbench/team/DONE.txt` with one line (what is done, how it was checked); the agent sees it within 15 s and stops every member at once, so the attempt does not run on to the limit. Other workers are told who owns "done" and not to write the file; the agent records who wrote it. With one member the same text is a stop rule for the solo. Any mode can switch it on with `--done-owner`. The owner is told to stay until it has written the file; if it still ends its turn without the file while teammates work, the agent resumes its session and asks it again, at most once per `owner_recheck_sec` (300 s) of its launches. The others are told to stay available once their part is complete, checking the team notes every few minutes with `sleep 300`, not to poll for the file in a tight loop (on 2026-11-27 a member whose part was done polled for DONE.txt every 3 s for 105 minutes, about $109 of cache reads, after its owner had left without writing it).

Workers whose CLI stops with an error before the limit (an error result, a non-zero exit, or no result at all) are started again, at most `--error-relaunches` times (default 5): after a context-limit ending (`blocking_limit`, `prompt_too_long`) in a new session with the first prompt re-rendered and a note that the earlier session's work is in the working directory and the team notes; after other errors by resuming the session. Each launch's ending and the reason for each restart are in the trial's `orgagent.json` (member_records) and in the run record (`relaunches`). A launch the route ended with a server-side error (HTTP 5xx such as `API Error: 503` or 529, `members.route_error`) does not count against `--error-relaunches`: the agent waits 60 s and resumes the session, again and again until the limit, and counts these as `route_relaunches` in the member's record. On 2026-11-27 a 503 outage of the user-settings route ("upstream unavailable") made every launch end after ~190 s of CLI retries and used up every member's relaunches within 16 minutes. Time lost in an outage is still lost: an attempt with many route relaunches is not comparable with one without.

A launch the route refused outright (HTTP 401 or 403: authentication, or an account that cannot pay; `members.route_refused`) stops the whole attempt: every member is stopped, nobody is relaunched, and the agent records `route_refused` (member, time, the error text) in its summary. The runner saves that attempt as it ended (Harbor still grades the code left behind; treat it as void, not as a score), starts no further attempt or arm, writes `stopped.json` in the run folder and the reports, and the command exits with code 3. On 2026-11-27 from 12:49Z the user-settings route answered `API Error: 403 预扣费额度失败, 当前可支配额度: ＄2.540770` (the route account's balance below one request's pre-charge): the CLI retried each launch ten times, every member used up its error relaunches, and the next arm then did the same for another 25 minutes. Retrying cannot help until a person fixes the account. A plan's usage limit (`API Error: 429`, "You've hit your limit", "usage limit reached"; on `--route subscription`, or an agy member's quota error) stops the attempt and the run the same way: relaunching cannot help until the limit resets, and an attempt cut by it is void.

`--keep-going` resumes a worker that ends its turn normally before the limit, with a note that the attempt goes on and that it should check the task against its statement and tests, fix and go on; again and again, at most once a minute, until less than 180 s remain or (with `--done-owner`) DONE.txt is written. The owner of "done" (and a solo with the stop rule) gets its own note: DONE.txt is not written yet; if the task is complete and checked, write it now, otherwise fix and go on. The workers' note says not to take the task as complete, which would take the owner's stop away. It is part of the run setup, not of the harness, so an improver cannot change it, and it replaces the harness's own continues for workers. Without it a Claude Code member in print mode ends its turn when it thinks it is done: on 2026-11-27 every member of the done-owner batches ended 5–30 minutes into a 2-hour (team) or 8-hour (solo) attempt, claiming completion at 0–14 of 42 points, and no owner of "done" ever wrote DONE.txt, so neither working past the plateau nor stopping it could be measured. With `--keep-going` the arm without an owner works to the limit, as members did in the merged-task runs, and the owner's DONE.txt is the only early stop.

`--member-compact off` is for routes whose usage reports cannot be trusted. The member CLI compacts its session, and refuses its next request as too long, from the token counts the route reports. On 2026-11-27 the user-settings route reported 0.4–1.1 M cache-read tokens on the first request of fresh sessions whose real size is about 40–85 K, so members compacted their task prompt away or stopped at once with "Prompt is too long" (`blocking_limit`), and runs ended at 0 points. `off` sets `DISABLE_AUTO_COMPACT=1` and `CLAUDE_CODE_BLOCKING_LIMIT_OVERRIDE` for the members (`members.COMPACT_OFF_ENV`): no compaction and no block on those counts; a request that is really too long fails at the API and the member starts again in a new session. Default `cli` (the CLI's own behaviour). The reported cost of such runs is inflated by the phantom cache reads.

`--snapshot-every N` saves the working directory's change against its start commit every N seconds and once at the end (a binary git patch, with its own index and object store, so the members' repository is not touched; `build/` is left out). The patches go to the trial's agent folder as `snapshots.tgz`, for grading afterwards (score over time, time to the final score). It needs git in the task image (the toy tasks have none; the PyG and Glaze tasks do).

The team's shared folder `/orgbench/team` (plan, requests, cases, reports) is kept as it stands at the end of every attempt: `team.tgz` in the trial's agent folder, without `target/` and `node_modules/`, and not at all above 20 MB packed (`team_folder` in the agent's summary says which).

## What a run leaves

`runs/<time>-<mode>/`:

- `config.json`: all parameters and switches;
- `attempts.jsonl`: one line per attempt: task, harness commit, score, per-item results, usage, Harbor job folder;
- `improve.jsonl`: one line per improvement: commits before and after, exit code, time, usage, harness size;
- `harness/`: the harness repository, one commit per improvement;
- `harness-versions/<commit>/`: the harness content each attempt actually used;
- `memory/<attempt>/in|out/`: snapshots of the solvers' notes before and after each attempt;
- `state/`: what is carried between attempts (notes, session ids, code package);
- `harbor/`: Harbor's raw job folders, with member output streams, command logs and verifier logs;
- `report.zh-CN.md`: score and usage tables, every improvement, every item passed or failed.
