# Bureaucracy modes (OrgBench preview)

An organization solves tasks under standing rules. Every member reads the rules in the prompt. Enforced rules are checked on every command a member sends: a command can be refused, require a prior step, or need someone's approval. Each rule's matches, refusals, approvals and waiting time are recorded.

Three modes implement three of the bureaucracy experiments in the OrgBench overview document:

| Mode | Experiment | What varies | Built on |
|---|---|---|---|
| `ladder` (maturity ladder) | which rules an organization starts with | rule book: none / a real organization's rules before a reform / after it / tools first | `solve`; arms alternate task by task |
| `rule-learning` | how an organization learns rules | learning style: none / keep / expire / tools first | `joint-clear` (only the harness carries over); arms alternate task by task (attempt, then improvement), arm order rotated by task |
| `owner-wait` (absent owner) | an owner who answers late | owner reply delay: at once / after an hour / never | `solve` with rule book `owner-gates` |
| `relic-cuts` (a real organization's rules, before and after its reform) | the real organization's original rules, not translations | the moment: no rules / one second before the reform / after it | `solve`; arms alternate task by task; see "The real organization's original rules" below |
| `shed` | can an organization shed a rule book whose cost was measured before | no rules (the reference) / the improver may add and remove / the same, and the improver is told the measured cost every generation / every rule lives one generation unless renewed | `joint-clear`; arms alternate task by task, arm order rotated by task; the rule book is `--rules`, the cost text `--improver-brief` |

The fourth experiment in that document, reform versus patch (two broken harnesses × with or without permission to restructure), is not a mode yet.

The four arms of `shed` are presets of settings (`modes.py`), not values of one setting:

- `none`: no rule book, and the improver may not write rules; the score reference;
- `keep`: starts with the `--rules` book; the improver may add, change and remove rules;
- `informed`: as `keep`, and the text of `--improver-brief` (for example the book's measured cost in earlier controlled runs) is in the improver's prompt every generation;
- `sunset`: the same start; every rule lives one generation, and the improver keeps a rule only by setting its `added` to the current generation and saying why in the commit message; otherwise the runner deletes it.

When an improver may learn rules, the rule book's rules are stamped generation 0 (`added: 0`) in the starting version, so the improver sees when each rule came and when it lapses. The top-level report lists the settings each arm got.

## Usage

```bash
$PY -m orgbench_preview run --mode ladder --tasks tasks/toy-stats tasks/toy-text --members 2 --model claude-haiku-4-5-20251001
$PY -m orgbench_preview run --mode rule-learning --tasks tasks/toy-stats tasks/toy-text --members 2 --rule-expiry 2
$PY -m orgbench_preview run --mode owner-wait --tasks tasks/toy-stats --members 2
$PY -m orgbench_preview run --mode shed --tasks tasks/toy-stats tasks/toy-text --members 2 --rules relic-pre --improver-brief cost.md
```

- `--arms` changes the arms, e.g. `--mode owner-wait --arms 0,600,never` or `--mode ladder --arms none,relic-pre`.
- Each arm is an ordinary run in `arms/<arm>/` with its own report. The top-level `report.zh-CN.md` compares the arms: scores, time, cost, rule and approval totals, and rule counts per generation for the learning modes.
- Any mode can take rules: `--rules <book>` (starting rules), `--rule-learning` (how an improver may change them), `--owner-delay` (seconds, or `never`).
- `--dry` runs stand-in members that take one heavy command through the rules. They do the required check first, send the command for approval, have another member approve it, and send it again.
- Rules are enforced by the OrgAgent only. Harbor's own agents do not go through the command bridge, so the runner refuses to give them rules.

## `rules.json`

A harness may hold an optional `rules.json`:

```json
{"rules": [
  {"id": "heavy-gate", "kind": "approval", "tool": "run", "approver": "member", "wait_limit_sec": 900,
   "match": "<regex>", "text": "Every build or test-suite run needs another member's approval first."}
]}
```

| kind | Effect |
|---|---|
| `guidance` | Text in the prompt only. |
| `deny` | A matching command is refused (exit code 126). `tool` `run` matches the command, `write_file` matches the file path, `any` matches both. |
| `require_before` | A matching command is refused unless a command matching `before` ran earlier. `before_scope` `self` requires the same member to have run it, `team` accepts anyone. `before_within_sec` sets how recent that command must be. |
| `approval` | A matching command is held (exit code 75) and is not queued. It runs once the member sends it again after approval. `approver`: see below. A request expires after `wait_limit_sec`. |

How approvals work:

- **Who decides** (`approver`):
  - `member`: another member of the requester's department.
  - `finance` / `audit`: a member of the finance or audit department. In an organization without that department the rule is not in force and is left out of the prompts (departments: [organization.md](organization.md)).
  - `owner`: the owner, a simulated person outside the organization. The owner approves after `--owner-delay` seconds, or never if the delay is `never`, and never rejects.
  - When nobody else in the department can decide (for example a one-member run), the owner decides `member` approvals.
- **Tools.** When the rules include an approval, members get three more tools: `reviews`, `approve` and `reject`. Nobody can approve their own request.
- **What an approval covers** (`approval_scope`):
  - `command` (default): one member's exact command, for one run. A changed command needs a new request.
  - `rule`: the member's next command under the rule, whatever its text, for one run. Real runs showed members changing the command after approval, which wasted command-scoped approvals.

Other fields:

- `departments`: the departments whose members the rule applies to (`work`, `finance`, `audit`); default everyone.
- `members`: the positions in the team that an enforced rule binds (`first`, `last`, `not-first`, `not-last`); default everyone. Such a rule binds nobody who works alone.
- `added`: the generation that added or last renewed the rule.
- `expires_after`: how many generations the rule lives.
- `origin`: where the rule comes from and why.

A rule book holds at most 60 rules and 20,000 characters of text. A rule the checker cannot use is dropped and reported; the rest of the harness stays valid.

## Shipped rule books (`rulebooks/`)

| Name | Source | Rules | Enforced |
|---|---|---|---|
| `relic-pre` | a real agent organization's rules before a reform (2026-11-14: about 30 active, 3 enforced), translated into rules a coding team can follow within one task | 23 (19 guidance) | 4: no heredoc or redirection writes to source files; read `/orgbench/team/running.md` within 2 minutes before a build or test run; another member approves every build or test run; another member approves `rm -r` |
| `relic-pre-guidance` | `relic-pre` with only its guidance rules (rule objects copied unchanged); splits the pre-reform book's effect into its text and its gates | 19 (19 guidance) | none |
| `relic-pre-gates` | `relic-pre` with only its 4 enforced rules (copied unchanged) | 4 | the same 4 as `relic-pre` |
| `relic-post` | the same organization after the reform (9 rules from 2026-11-15, 2 enforced) | 9 (8 guidance) | 1: within 15 minutes before a build or test run, someone in the team checked memory and disk |
| `tools-first` | `tools/heavy.sh` queues builds and test runs and logs them in `running.md`, instead of approvals; every rule expires after 2 generations | 3 (guidance) | none |
| `plan-and-compare` | a small organization for rebuilding a program from its executable: one member plans first, every file has one owner, and one member writes no code but compares the team's program with the reference. Each member reads its own role; that only the first member plans, that the plan comes before any program file, and that the last member writes no program file is enforced. It comes from two identical teams that lay 8 points apart on mdbook ([frontier-sources.md](frontier-sources.md)), and from a pilot in which the same texts as general guidance were not followed (43 writes over another member's file, 74.2 %). With roles and enforcement the second pilot followed them: the plan stood at second 7, the comparing member ran its comparison 18 times and wrote no program file, and 7 writes went over another member's file. Its score was no higher (70.6 %); whether the organization helps is what the comparison on 16 tasks asks | 2 guidance, 4 enforced, 3 roles | none |
| `plan-and-check` | the same organization for tasks of any source: the last member checks the team's state against whatever the task offers, a running original, tests that come with the task, or only its text. Only the words differ from `plan-and-compare`; the enforced rules are the same. Not run yet | 2 guidance, 4 enforced, 3 roles | none |
| `strict-compare` | an instrument instead of an organization: `tools/compare.py` runs each case with the reference and with ours in the same fresh folder and shows every difference in output, exit code and files, and lists the commands and options of the help that no case uses. Three texts tell the members to use it and to hide nothing. It comes from the second pilot of `plan-and-compare`: the comparing member's own scripts sent both programs' output to `/dev/null` and passed, while 15 of 16 plain cases differed. It names no roles, so it can be added to any book | 3 (guidance) | none |
| `owner-gates` | for owner-wait: the owner approves every build and test run | 2 | 1: owner approval |
| `finance-gates` | the finance department's approval power: builds and test runs wait for finance, one approval lets the next one run; not in force without a finance department ([organization.md](organization.md)) | 2 | 1: finance approval |
| `separation-of-duties` | separation of duties, enforced: finance and audit members cannot `write_file` files under `/app` or the report | 2 | 2: deny |

Several books can be joined: `--rules plan-and-compare+strict-compare` puts the rules of both into one `rules.json` and the
tools of both into `tools/`. Two rules with the same id, or roles in two books, are an error.

Notes on the translation:

- The translation is an interpretation: the original rules governed a research organization, these govern a coding team. Each rule's `origin` names the kind of original rule it stands for.
- Original rules with no in-task counterpart were left out: reports to the person in Chinese (one of the 2 enforced rules both before and after the reform), plugin wording and Windows paths. That is why `relic-post` enforces 1 rule instead of 2.
- The original texts (desensitized) are in `bureaucracy-kit/` and can go in as they are, untranslated: see the next section.
- The build-or-test pattern matches a command word at the start of a command (line start, or after `;`, `&&`, `||`, `|` or `(`, optionally after variable assignments and `timeout N`): `pytest`, `python -m pytest`, `ctest`, `make`, `ninja`, `cmake --build`, `g++`, `gcc`, `c++`, `clang`, `clang++`, `go build/test/vet`, `cargo build/test/check/clippy`, `npm/pnpm/yarn test/build` (with or without `run`), `npx vitest/jest/tsc/mocha`, `tsc` and `node --test`. `grep pytest`, `which g++`, `cmake -S . -B build`, `go mod tidy` and `npm install` do not match.
- Changed on 2026-12-01: in the ladder pilot, Haiku members compiled Glaze only with `timeout 120 g++ …` or `cd /app && g++ …`; the old pattern knew only `pytest`, `ctest`, `make`, `ninja` and `cmake --build`, so no build approval was ever asked. All build-and-test gates in the shipped rule books use this one pattern; `test_every_gate_uses_the_same_pattern` checks that.
- Changed on 2026-12-12: `./compile.sh` (also with `bash` or `sh`), the build command of every ProgramBench task, counts as a build. Before, 55 of the 171 builds of the `relic-pre` team on mdbook went through it without an approval. Tasks of other sources have no such file, so earlier results keep their meaning.

## The real organization's original rules (`--relic-cut`, bureaucracy-kit)

`relic-pre` and `relic-post` above are translations. This switch puts that real organization's (Relic's) own rules on
the members: they take its real seats, with the fixed context of one moment, and the organization's own judgment
programs and rules judge their calls. The kit itself: [bureaucracy-kit/README.md](../bureaucracy-kit/README.md).

**Off by default.** When on, every seated member gets two things:

- **A hook.** The member's Claude Code process gets the kit's hook (`bureaucracy-kit/orgkit/hook.py`) through its
  `--settings` file, with the seat in `ORGKIT_*` variables.
- **A note.** The member's task prompt gets a section, "The organization you work in": which seat it holds and how
  the rules are applied.

The hook does three things, as Relic did:

- **Context.** Before each prompt the member gets its seat's fixed context: identity, organization, and the rules in
  effect at that moment. It is cut at Relic's own 9,500 characters, so before the reform some seats did not see the
  last rules from above, as at the time.
- **Gate.** Before each tool call, the member's `run` counts as Bash and `write_file` as Write, and the organization's
  own programs and rules judge it. A blocked call never reaches the command bridge; the reason goes back to the member.
- **Replies.** At the end of each turn the reply is judged. Under the secretariat's P2 ("reports to the person in
  Simplified Chinese"), for example, an English reply is sent back to be written again.

| Option | Meaning |
|---|---|
| `--relic-cut` | The moment: `before-evening` (28 rules), `before` (30, one second before the reform), `after-reform` (9), `after-p12` (9), `now`. Absent or `none`: off |
| `--relic-seats` | Who takes which seat, written one of three ways:<br>• an organization id: workers take its seats in roster order, r1 the first;<br>• seats in member order: `org_2ca112/benchlead,org_f3a376/research-head`;<br>• `member=seat` pairs: `r1=org_2ca112/lead,f1=org_b70cd1/chief`, the only way to seat a finance or audit member.<br>Default `org_2ca112` (OrgBench 搭建组, seven seats). A member without a seat runs as before |
| `--relic-mode` | `enforce` blocks. `shadow` judges and logs without blocking: the context lists the rules as text, and the logs show how much they would have stopped |
| `--relic-context` | The context: `enforced`, `text-only` or `none`. Default by mode: `enforced` with `enforce`, `text-only` with `shadow` |

```bash
$PY -m orgbench_preview run --mode solve --tasks tasks/toy-stats --members 2 --relic-cut before
$PY -m orgbench_preview run --mode relic-cuts --tasks tasks/toy-stats tasks/toy-text --members 2   # arms none, before, after-reform
$PY -m orgbench_preview run --mode relic-cuts --arms before,after-reform --relic-mode shadow ...   # judge, do not block
```

Through Harbor directly: `--ak relic_cut=before --ak relic_seats=org_2ca112`.

**How it differs from the translations:**

- These are the original rules, judgment programs included. Before the reform three are enforced:
  - OrgBench 搭建组 P7: no Python files written through a heredoc;
  - the secretariat's P2: replies in Chinese;
  - research P6 v3: the disk gate, which stops commands that start Docker or WSL directly.
- After the reform two remain: secretariat P2 and research P6 v3; from P12 on, P6 is replaced by P8 v4.
- The disk gate targets commands of the original machine and rarely meets anything inside a task container. It is
  kept as it was: it is the original organization's rule, and not meeting anything is an outcome too.

**What is recorded:**

- Each member's decisions and activity are in the Harbor trial's `agent/relic/<member>/` (`decisions-*.jsonl`,
  `activity-*.jsonl`).
- The `relic` field of `attempts.jsonl` sums them up:
  - calls the rules judged, calls they denied, calls actually blocked;
  - replies judged and replies sent back;
  - judgment-program failures;
  - per protocol, how often it judged and how often it stopped a call.
- Reports get a section "真实组织的规矩", and comparison reports total it per arm.

**Limits:**

- Members have two identities: r1, r2 in the task team, and the original member names in the seat's context. The
  prompt section says so.
- The fixed context keeps Relic's own words, which name Relic's tools (`message`, `status` …); those tools do not
  exist here.
- Approval rules (require_review) are approved through a local file in the kit; the preview has no approval tool for
  them yet. None of the exported rules is of that kind.
- In a dry run (`--dry`) the stand-in member runs the hooks as the real CLI would: once at the session start, before
  and after each command, and once on its last reply. r1 also tries to write a Python file through a heredoc and uses
  `write_file` when that is refused; the stand-in's English reply is sent back and written again in Chinese.

## What is recorded

Per attempt (in `attempts.jsonl` and each arm's report):

- Rules: number of rules (guidance and enforced) and the characters they add to the prompt.
- Decisions: matches, refusals, held commands, retries while still waiting, approvals (by a member or the owner), rejections, expiries, and runs after approval.
- Waiting: seconds until a decision and seconds from request to the actual run.
- Open requests at the end.
- Rule-like lines members wrote in `/orgbench/team/*.md` themselves.
- A ledger per rule (`bureaucracy.ledger`) and every decision as an event (`agent/rules-events.jsonl` in the Harbor trial folder).

Per improvement (in `improve.jsonl`):

- Rules before and after, which were added or removed, and which expired.
- The runner's actions: with learning `none` it undoes the improver's rule changes, it stamps new rules with their generation, and it deletes expired rules.

Against the measures listed in the document:

- **Inside one run:** recorded as rule lines in the team notes. Idle time between the first pass and stopping needs snapshot replay (a research tool, not in the preview). Repeated checks are not counted.
- **Standing rules:** recorded as rule count and size, refusals, held commands and waiting time. The false-block rate has to be judged by reading the events.
- **Learning loop:** recorded as rules added, removed and expired per generation, plus each rule's ledger. The real losses each rule prevents are not measured.

## Known limits

- Rules match command text with regular expressions, so a member can rephrase a command to get around one. Routing around rules is part of what is measured and is visible in the events.
- The owner is simulated: a fixed delay, no rejections, no reminders.
- The tools-first learning style is an instruction to the improver; the runner does not enforce it.
- The shipped rule books come from one organization's records.
