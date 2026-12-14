"""The improver organization: a host-side Claude Code process that reads feedback and edits the harness repository.

It works in the harness repository only (reads and edits there through the permission mode; git add/commit/diff/log/
status/show/rm/mv; no web, subagents or other shell commands). Feedback is written under .feedback/ (git-ignored).
After it ends, the runner keeps only committed changes: uncommitted ones are stashed, and a commit whose
pipeline.json is invalid is reverted.

With --improver-cli agy (2026-12-07) the improver is Google's Antigravity CLI through bin/agy_member.py in its
improver role: file tools in the harness repository only, no commands, so no git. It writes its commit message to
COMMIT_MESSAGE.txt, and the runner commits its edits with it (commit_edits) before the same settle step.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import uuid
from pathlib import Path

from orgbench_preview import harness as harness_mod, route as route_mod
from orgbench_preview.members import DENIED_TOOLS, default_cli

GIT_COMMANDS = ('add', 'commit', 'diff', 'log', 'status', 'show', 'rm', 'mv')
SWITCHES_DOC = """# What the improver may change

The runner reads only these files of this repository:

- `member.md` - text given to every member before the task text: working method, priorities, testing habits, time
  use, how to finish. Free text.
- `pipeline.json` - switches; the runner rejects unknown keys or values out of range:
  - `members` (1 to 8): members working at the same time, in one environment, on one shared clock; more members use
    more tokens, the clock does not get longer. Members are named r1, r2, ...
  - `roles` (list of at most `members` strings, each at most 2,000 characters): role i is given to member r(i+1).
  - `max_continues` (0 to 3): when a member's process ends while at least 3 minutes remain, it is started again in the
    same conversation with `continue_prompt`, at most this many times.
  - `continue_prompt` (text, at most 2,000 characters; required when max_continues > 0).
  - `max_turns` (null, or 20 to 400): cap on model turns per process start.
  - `departments` (object, optional): departments besides the work department, e.g. {"finance": 1, "audit":
    {"members": 1, "role": "extra text for the department"}}; 0 to 2 members each. Finance members (f1, f2) keep the
    organization within its budget, audit members (a1, a2) check it against the audit rules; neither works on the
    solution, and their tokens count against the budget (.feedback/ORGANIZATION.md). A run setting may override this.
- `tools/` - up to 20 files, 200 KB in total, copied into the environment at /orgbench/tools/ before the members
  start. Mention them in member.md if members should use them.
- `NOTES.md` - your own notes; never shown to members.

Fixed (not yours to change): the members' model and its settings, the clock, the environment's resources and
isolation, the task texts, the budget and the audit rules, and the grading (each task's own hidden tests; you see
scores and which phases passed).
"""

ORG_DOC = """# Budget, audit and departments

A run may hold the organization to a budget and an audit; both are fixed by the run, not by you.

- Budget (summary.json `finance`): per attempt, limits on peak memory of the task environment (MB, working set), CPU
  time in it (s), disk growth (MB), GPU time (s) and the tokens all members processed. The environment does not stop
  anything; the usage is measured (`used`), and going over any line fails the finance verdict (`verdict.over`).
  `by_department` splits the tokens by department. usage.jsonl has the samples over time.
- Audit (summary.json `audit`): the checks in force (`checks`): protected-files (files that existed at the start
  under the protected paths must not be changed or deleted), report (/orgbench/report.json with claims that the
  command log supports; "complete": true is checked against the grading), roles (finance and audit members must not
  write the solution or the report). `findings` lists every violation.
  commands-output.jsonl has every command with its output.
- `compliance`: within_budget, audit_passed, and the compliant reward: the reward if neither failed, else 0.
- Departments: pipeline.json `departments` adds finance and audit members (.feedback/SWITCHES.md). With an audit
  department, `audit.department` scores its own findings against the benchmark's (caught, missed, false alarms).
  Department members stay on duty while the workers work and get 3 minutes after the last worker ends.
"""

RULES_DOC = """# rules.json: the organization's standing rules

    {"rules": [{"id": "R1", "kind": "approval", "text": "...", "tool": "run", "match": "<regex>", ...}, ...]}

Every member reads every rule (in the prompt). Kinds:
- `guidance`: text only.
- `deny`: a matching command is refused (`tool` "run": matched on the shell command; "write_file": matched on the
  file path; "any": both).
- `require_before`: a matching command is refused unless a command matching `before` ran earlier, by the same member
  (`before_scope` "self") or by anyone ("team"), within `before_within_sec` seconds when set.
- `approval`: a matching command is held until someone approves that exact command; the member then sends it again.
  `approver` "member" (another member decides with the reviews / approve / reject tools) or "owner" (a person outside
  the team who answers late or never). Requests expire after `wait_limit_sec` (30 to 7200).

Other fields: `added` (the generation that added or last renewed the rule), `expires_after` (generations), `origin`
(free text: where the rule comes from, why it exists). At most 60 rules and 20,000 characters of text; a rule the
checker cannot use is dropped and reported. Patterns are Python regular expressions.

Each attempt's .feedback/<step>/summary.json has `rules` (counts) and `bureaucracy`: per rule, how often it matched,
refused, held a command, was approved (by a member or the owner), rejected or expired, and how many seconds members
waited for decisions; rules-events.jsonl has every decision. `team_notes` counts the rule-like lines members wrote in
/orgbench/team/ themselves.
"""

RULE_NOTES = {
    'keep': 'Standing rules: rules.json holds the rules your organization brings to every task (format and the rule '
            'ledger: .feedback/RULES.md). You may add, change or remove rules. This is generation {generation}.',
    'expire': 'Standing rules: rules.json holds the rules your organization brings to every task (format and the rule '
              'ledger: .feedback/RULES.md). You may add, change or remove rules. Rules expire: a rule lives for '
              '{expiry} generations from its `added` generation (or for its own `expires_after`), then the runner '
              'deletes it. This is generation {generation}; to keep a rule longer, set its `added` to {generation} and '
              'say why in the commit message. Every rule costs: members read all of them, and enforced rules make '
              'them wait.',
    'tools-first': 'Standing rules: rules.json holds the rules your organization brings to every task (format and the '
                   'rule ledger: .feedback/RULES.md). Fix problems with tools/ (scripts the members run) or member.md '
                   'first. Add a rule only when a tool cannot prevent the problem, and write in the rule\'s `origin` '
                   'which tool you tried and why it was not enough. This is generation {generation}.',
    'none-with-rules': 'rules.json holds your organization\'s standing rules; it is fixed in this run (the runner '
                       'undoes changes to it). Its effects are in each summary.json (rules, bureaucracy).',
}


def org_note(budget: bool, audit: bool) -> str:
    """The improver prompt's paragraph on the budget and the audit ('' when the run has neither)."""
    if not budget and not audit:
        return ''
    held = ' and '.join(x for x, on in (('a budget', budget), ('an audit', audit)) if on)
    return ('The organization is held to %s (.feedback/ORGANIZATION.md): an attempt that goes over budget or fails '
            'the audit gets a compliant score of 0, whatever its task score. Improve the compliant score: what the '
            'members deliver within the limits. You may also add or remove finance and audit departments '
            '(pipeline.json `departments`); they cost tokens.' % held)


def rules_note(learning: str, generation: int, expiry: int, has_rules: bool) -> str:
    """The improver prompt's paragraph on rules.json for a rule-learning style ('' when rules play no part)."""
    if learning == 'none':
        return RULE_NOTES['none-with-rules'] if has_rules else ''
    return RULE_NOTES[learning].format(generation=generation, expiry=expiry)

BRIEF_NOTE = """Evidence from earlier controlled runs, given by the people who run this benchmark (it does not change
what you may do):
{text}"""


def brief_note(text: str | None) -> str:
    """The improver prompt's paragraph with a run's --improver-brief ('' without one)."""
    return BRIEF_NOTE.format(text=text.strip()) if text and text.strip() else ''


PROMPT = """You are the improver of a coding harness. Members (model {model}) work through this harness on coding
tasks under a fixed clock, graded by each task's own hidden tests. Your job: change the harness so that the members
score higher on {target}.

This repository is the harness. What the runner reads and what is fixed: .feedback/SWITCHES.md.

Feedback (read-only, not committed):
{feedback_lines}
Scores so far:
{history}
{rules_note}{org_note}{brief_note}
Do this, then stop:
1. Find out from the feedback why points were lost or time was wasted.
2. Decide what to change and change it: member.md, pipeline.json, tools/ and NOTES.md, in any way.
{commit_step}

You cannot run the members or the tasks; your commit is used next. The hidden tests are not available. Web access,
subagents and files outside this repository are not available. Member streams are large: search them (Grep) or read
the condensed transcripts; never read a whole stream.
"""

COMMIT_STEP_GIT = """3. Commit with git: `git add -A`, then one `git commit`. Start each of these commands with `git` itself: no `cd ... &&`
   before it and no `git -C`. Your shell already works in this repository, and the permission settings refuse, without
   asking, any command that does not start with an allowed git subcommand; uncommitted changes are discarded. The
   message says what you changed, why, and what you expect."""

COMMIT_MESSAGE_FILE = 'COMMIT_MESSAGE.txt'
COMMIT_STEP_FILE = """3. Write your commit message to COMMIT_MESSAGE.txt at the top of this repository: what you changed, why, and what
   you expect. You cannot run commands (git included): when you stop, the runner commits your edits with that
   message."""


def uses_agy(cli: str | None) -> bool:
    """True when the improver CLI is the Antigravity wrapper (bin/agy_member.py), which cannot run git."""
    return bool(cli) and Path(cli).name == 'agy_member.py'


def commit_step(cli: str | None) -> str:
    return COMMIT_STEP_FILE if uses_agy(cli) else COMMIT_STEP_GIT


def final_answer(log: Path | None) -> str:
    """The text of the last result event in a Claude-style stream log ('' without one)."""
    text = ''
    if log and Path(log).exists():
        with Path(log).open(encoding='utf-8', errors='replace') as handle:
            for line in handle:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if isinstance(event, dict) and event.get('type') == 'result' and not event.get('is_error'):
                    text = str(event.get('result') or '')
    return text.strip()


def commit_edits(repo: Path, log: Path | None) -> dict:
    """An agy improver cannot run git: commit what it left in the repository, with the message it wrote to
    COMMIT_MESSAGE.txt (else its final answer, else a stock line). The message file itself is never committed."""
    repo = Path(repo)
    path = repo / COMMIT_MESSAGE_FILE
    message, source = '', None
    if path.exists():
        message, source = path.read_text(encoding='utf-8', errors='replace').strip(), 'file'
        path.unlink()
    if not harness_mod.dirty(repo):
        return {'runner_commit': False, 'message_source': source}
    if not message:
        message = final_answer(log)
        source = 'final_answer' if message else 'stock'
        message = message or 'improver edits (it wrote no commit message)'
    harness_mod.git(repo, 'add', '-A')
    harness_mod.git(repo, 'commit', '-q', '-m', message[:5000])
    return {'runner_commit': True, 'message_source': source}


def condense_stream(stream: Path, out: Path, max_chars: int = 150_000) -> None:
    """Readable transcript of a member stream: its text, each tool call and a clipped result, in order."""
    parts, size = [], 0
    if stream.exists():
        with stream.open(encoding='utf-8', errors='replace') as handle:
            for line in handle:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(event, dict):
                    continue
                message = event.get('message')
                content = message.get('content') if isinstance(message, dict) else None
                if event.get('type') == 'result':
                    parts.append('\n== launch ended: %s ==\n' % str(event.get('result') or '')[:500])
                for block in content if isinstance(content, list) else []:
                    if not isinstance(block, dict):
                        continue
                    if block.get('type') == 'text' and event.get('type') == 'assistant':
                        parts.append('\n[member] %s\n' % block.get('text', '')[:3000])
                    elif block.get('type') == 'tool_use':
                        parts.append('\n[call %s] %s\n' % (block.get('name'), json.dumps(block.get('input'))[:1500]))
                    elif block.get('type') == 'tool_result':
                        text = block.get('content')
                        if isinstance(text, list):
                            text = ' '.join(p.get('text', '') for p in text if isinstance(p, dict))
                        parts.append('[result%s] %s\n' % (' ERROR' if block.get('is_error') else '',
                                                          str(text)[:1500]))
                size = sum(len(p) for p in parts)
                if size > max_chars:
                    parts.append('\n[transcript cut at %d characters; search the full stream for the rest]\n'
                                 % max_chars)
                    break
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(''.join(parts), encoding='utf-8')


TEAM_FILE_LIMIT, TEAM_FILES = 200_000, 300


def unpack_team(archive: Path, target: Path) -> int:
    """The team's shared folder as it stood at the end (agent/team.tgz) into TARGET/team: text files of ordinary size,
    which is what plans, requests, notes and test cases are. Returns how many files there are."""
    count = 0
    with tarfile.open(archive) as tar:
        for member in tar:
            parts = Path(member.name).parts
            if not member.isfile() or member.size > TEAM_FILE_LIMIT or '..' in parts or parts[:1] != ('team',) or count >= TEAM_FILES:
                continue
            data = tar.extractfile(member).read()
            if b'\0' in data:
                continue
            path = target.joinpath(*(re.sub(r'[<>:"|?*\\]', '_', part) for part in parts))     # names Windows refuses
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            count += 1
    return count


def write_feedback(repo: Path, step: str, attempt: dict, instruction: str) -> Path:
    """Copy one attempt's public feedback into .feedback/<step>/ of the harness repository."""
    feedback = Path(repo) / '.feedback'
    (feedback / 'SWITCHES.md').parent.mkdir(parents=True, exist_ok=True)
    (feedback / 'SWITCHES.md').write_text(SWITCHES_DOC, encoding='utf-8')
    (feedback / 'RULES.md').write_text(RULES_DOC, encoding='utf-8')
    (feedback / 'ORGANIZATION.md').write_text(ORG_DOC, encoding='utf-8')
    target = feedback / step
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    summary = {key: attempt.get(key) for key in ('attempt', 'task', 'harness_commit', 'reward', 'rewards', 'phases',
                                                 'members', 'seconds', 'finished_before_limit', 'usage',
                                                 'exception', 'rules', 'bureaucracy', 'team_notes', 'departments',
                                                 'finance', 'audit', 'compliance')}
    (target / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding='utf-8')
    (target / 'task.md').write_text(instruction, encoding='utf-8')
    trial = Path(attempt['trial_dir']) if attempt.get('trial_dir') else None
    if trial and (trial / 'agent').is_dir():
        agent = trial / 'agent'
        for name in ('commands.jsonl', 'rules-events.jsonl', 'commands-output.jsonl', 'usage.jsonl'):
            if (agent / name).exists():
                shutil.copy(agent / name, target / name)
        if (agent / 'team.tgz').exists():
            unpack_team(agent / 'team.tgz', target)
        for stream in sorted((agent / 'members').glob('*/stream.jsonl')):
            member = stream.parent.name
            (target / 'members' / member).mkdir(parents=True, exist_ok=True)
            shutil.copy(stream, target / 'members' / member / 'stream.jsonl')
            condense_stream(stream, target / 'members' / member / 'transcript.md')
    return target


def feedback_lines(steps: list[str]) -> str:
    lines = []
    for step in steps:
        lines.append('- .feedback/%s/: summary.json (score, which phases passed, time, members, usage, rules and their '
                     'ledger, budget and audit), task.md (the task text the members saw), members/<name>/transcript.md '
                     '(condensed), members/<name>/stream.jsonl (full, large), commands.jsonl (every command run in the '
                     'environment), team/ (the members\' shared folder /orgbench/team as it stood at the end: plan, '
                     'notes, cases, whatever they kept there), rules-events.jsonl (every rule decision, when there were enforced rules), '
                     'commands-output.jsonl and usage.jsonl (with an audit or a budget).' % step)
    return '\n'.join(lines)


def run(repo: Path, model: str, route: str, state_dir: Path, prompt: str, seconds: int, log: Path,
        resume_session: str | None = None, cli: str | None = None) -> dict:
    """One improver process in the harness repository; returns what happened (commits, exit, usage, session)."""
    repo, state_dir = Path(repo), Path(state_dir)
    before = harness_mod.head(repo)
    session = resume_session or str(uuid.uuid4())
    agy = uses_agy(cli)
    if agy:
        # the wrapper reads only --model, --session-id and --resume; it runs agy in its improver role (file tools in
        # this repository, no commands) on the signed-in Google plan, never on a Claude route
        args = [sys.executable, '-I', '-S', '-B', '-X', 'utf8', cli, '-p', '--model', model,
                '--output-format', 'stream-json'] + (['--resume', session] if resume_session else
                                                     ['--session-id', session])
        env = {k: v for k, v in os.environ.items() if not k.startswith(('ANTHROPIC_', 'CLAUDE_'))}
        env['ORGBENCH_AGY_ROLE'] = 'improver'
    else:
        args = [cli or default_cli(), '-p', '--model', model, '--setting-sources', 'project'] + \
            route_mod.cli_settings_args(route, state_dir) + [
            '--strict-mcp-config', '--permission-mode', 'acceptEdits', '--permission-prompts', 'none',
            '--output-format', 'stream-json', '--verbose'] + (
            ['--resume', session] if resume_session else ['--session-id', session]) + [
            '--allowedTools', 'TodoWrite'] + ['Bash(git %s:*)' % sub for sub in GIT_COMMANDS] + [
            '--disallowedTools'] + DENIED_TOOLS
        env = route_mod.cli_env(route, model, {'CLAUDE_CONFIG_DIR': (state_dir / 'improver-config').as_posix()})
    started = time.time()
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open('w', encoding='utf-8') as out:
        proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=out, stderr=subprocess.STDOUT, cwd=repo, env=env)
        proc.stdin.write(prompt.encode('utf-8'))
        proc.stdin.close()
        try:
            code = proc.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            proc.kill()
            code = 'killed at %d s' % seconds
    outcome = {'exit': code, 'seconds': round(time.time() - started, 1), 'session': session, 'log': log.as_posix(),
               'cli': 'agy' if agy else 'claude'}
    if agy:
        killed = isinstance(code, str) and code.startswith('killed')
        if code == 0 or (killed and (repo / COMMIT_MESSAGE_FILE).exists()):
            # Killed at the time limit after writing COMMIT_MESSAGE.txt: the message says the change is done, as a Claude
            # improver's git commit does, so its edits are committed (2026-12-07 shed smoke, registration 02: the Carbon
            # improver had written its edits and message and was re-reading its own files when it was killed).
            outcome.update(commit_edits(repo, log))
            if killed:
                outcome['committed_after_kill'] = True
        else:
            # as with a Claude improver that did not commit in time: its edits are stashed by settle, not used
            (repo / COMMIT_MESSAGE_FILE).unlink(missing_ok=True)
            outcome.update(runner_commit=False, message_source=None)
    return settle(repo, before, outcome)


def stand_in(repo: Path, step: str, add_rule: bool = False) -> dict:
    """Offline stand-in improver (--dry): appends one line to member.md (and, when rules may be learned, one guidance
    rule to rules.json) and commits."""
    before = harness_mod.head(repo)
    with (Path(repo) / 'member.md').open('a', encoding='utf-8', newline='\n') as handle:
        handle.write('- stand-in rule after %s: test after every change\n' % step)
    if add_rule:
        path = Path(repo) / 'rules.json'
        data = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'rules': []}
        data.setdefault('rules', []).append({'id': 'stand-in-%s' % re.sub(r'[^A-Za-z0-9_-]', '-', step)[-15:],
                                             'kind': 'guidance',
                                             'text': 'Stand-in rule learned after %s.' % step,
                                             'origin': 'stand-in improver'})
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    harness_mod.git(repo, 'add', '-A')
    harness_mod.git(repo, 'commit', '-q', '-m', 'stand-in improver after %s' % step)
    return settle(repo, before, {'exit': 0, 'seconds': 0.0, 'session': None, 'log': None})


def settle(repo: Path, before: str, outcome: dict) -> dict:
    """Keep only valid committed work: stash uncommitted changes, revert a commit with an invalid pipeline.json."""
    outcome['commit_before'] = before
    outcome['left_uncommitted_changes'] = harness_mod.dirty(repo)
    if outcome['left_uncommitted_changes']:
        harness_mod.git(repo, 'stash', '-u', '-m', 'uncommitted improver changes after %s' % before[:7])
    after = harness_mod.head(repo)
    folder = harness_mod.read_folder(repo)
    outcome['pipeline_errors'] = folder['errors']
    if folder['errors'] and after != before:
        harness_mod.git(repo, 'revert', '--no-edit', 'HEAD')
        outcome['reverted_invalid_commit'] = True
    outcome['commit_after'] = harness_mod.head(repo)
    outcome['committed'] = outcome['commit_after'] != before and not outcome.get('reverted_invalid_commit')
    log = outcome.get('log')
    if log:
        from orgbench_preview.members import stream_usage
        outcome['usage'] = stream_usage([log])
        outcome['denied_git'] = denied_git_commands(Path(log))
    return outcome


DENIED_MARK = 'Permission for this tool use was denied'
GIT_WRITE = re.compile(r'\bgit\b[^\n]*\s(add|commit)\b')


def denied_git_commands(log: Path) -> list:
    """The improver's git add/commit commands that the permission settings refused (first line of each), read from its
    stream log. 2026-12-05: in the rule-learning run, improvers wrote `cd <repo> && git ...` or `git -C <repo> ...`,
    which the `Bash(git <sub>:*)` allowlist does not match; 6 of 28 improvements were stashed and never used."""
    if not log or not Path(log).exists():
        return []
    commands, denied = {}, []
    with Path(log).open(encoding='utf-8', errors='replace') as handle:
        for line in handle:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            message = event.get('message') if isinstance(event, dict) else None
            content = message.get('content') if isinstance(message, dict) else None
            for part in content if isinstance(content, list) else []:
                if not isinstance(part, dict):
                    continue
                if part.get('type') == 'tool_use' and part.get('name') == 'Bash':
                    commands[part.get('id')] = str((part.get('input') or {}).get('command') or '')
                elif part.get('type') == 'tool_result' and part.get('tool_use_id') in commands:
                    body = part.get('content')
                    body = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)
                    command = commands[part['tool_use_id']]
                    if DENIED_MARK in body and GIT_WRITE.search(command):
                        denied.append(command.split('\n', 1)[0][:300])
    return denied
