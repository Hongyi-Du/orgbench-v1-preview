"""Member CLI processes: their prompt, their command line (Claude Code) and the usage read from their output streams.

A member is a host-side `claude -p` process. It reaches the task environment through two MCP tools, `run` and
`write_file` (bin/orgbench_mcp.py, server name "env"), and through the trial's shell entry (bin/orgbench-exec) for its
own name; sleep and date are its only other shell commands. Web, subagents, notebooks, skills and PowerShell are off;
reads and edits on the host are limited to its own folder by the permission mode, and anything that would need a
permission prompt is refused.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENTRY = (ROOT / 'bin' / 'orgbench-exec').as_posix()
MCP_SERVER = (ROOT / 'bin' / 'orgbench_mcp.py').as_posix()
MCP_TOOLS = ['mcp__env__run', 'mcp__env__write_file']
REVIEW_TOOLS = ['mcp__env__reviews', 'mcp__env__approve', 'mcp__env__reject']   # only with approval rules
MEMBER_NAMES = tuple('r%d' % i for i in range(1, 9))
DENIED_TOOLS = ['WebFetch', 'WebSearch', 'Task', 'Agent', 'NotebookEdit', 'Skill', 'PowerShell']
# Departments (orgbench_preview/finance.py, audit.py): the work department's members are r1.., the others f1.., a1..
DEPARTMENTS = ('work', 'finance', 'audit')
PREFIX = {'work': 'r', 'finance': 'f', 'audit': 'a'}
DEPARTMENT_JOBS = {'work': 'solves the task', 'finance': 'keeps the organization within its budget',
                   'audit': 'checks the organization against the rules it is audited on'}


def department_members(department: str, count: int) -> list[str]:
    return ['%s%d' % (PREFIX[department], i) for i in range(1, count + 1)]


def default_cli() -> str:
    for candidate in (os.environ.get('ORGBENCH_CLAUDE'), os.path.expanduser('~/.local/bin/claude.exe'),
                      os.path.expanduser('~/.local/bin/claude'), shutil.which('claude')):
        if candidate and os.path.exists(candidate):
            return candidate
    return 'claude'


def plain_model(model_name: str | None) -> str:
    if not model_name:
        raise ValueError('a model is required (harbor run -m <model id>)')
    return model_name.split('/', 1)[1] if '/' in model_name else model_name


def render_prompt(member: str, members: list[str], instruction: str, workdir: str, deadline_epoch: float,
                  member_md: str, role: str = '', notes_kept: bool = False, tools: list[str] | None = None,
                  exec_timeout: int = 600, exec_max_timeout: int = 1800, entry: str = ENTRY,
                  mcp_tools: bool = False, rules_text: str = '', org: dict | None = None,
                  sections: list[str] | tuple = ()) -> str:
    """A member's first prompt. org: department -> members, when the organization has departments besides work;
    sections: extra prompt sections (budget, audit, the member's department), placed after the rules."""
    minutes = max(1, int(round((deadline_epoch - time.time()) / 60)))
    deadline = time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime(deadline_epoch))
    team = ''
    if len(members) > 1:
        team = ' (one of %d members: %s)' % (len(members), ', '.join(members))
    time_line = ('Time: you have until %s, about %d minutes from now. Work stops then, and what is in %s at that '
                 'moment is graded. `date` shows the time.' % (deadline, minutes, workdir))
    if mcp_tools:
        parts = ['# Environment', '',
                 'You are %s%s. You work on a coding task in a Linux environment that you reach through two tools:'
                 % (member, team), '',
                 '- `run`: runs a shell command (bash -c) inside the environment, in %s, and returns its output and '
                 'exit code. Use it to read files (cat, sed -n, grep), make small edits, and run tests and builds. A '
                 'command stops after %d seconds unless you pass timeout_seconds (at most %d); builds and full test '
                 'runs can take many minutes, so pass a timeout that covers them.' % (
                     workdir, exec_timeout, exec_max_timeout),
                 '- `write_file`: creates or replaces a file inside the environment with exactly the content you '
                 'give (parent folders are created). Use it for every new or rewritten file; do not put file contents '
                 'into a shell command or a heredoc.', '',
                 'The environment has no internet. Your own folder on this computer is only for scratch notes; nothing '
                 'else on this computer is part of the task.', '', time_line]
        return _prompt_rest(parts, member, members, instruction, workdir, member_md, role, notes_kept, tools,
                            rules_text, org, sections)
    parts = ['# Environment', '',
             'You are %s%s. You work on a coding task in a Linux environment that you reach through one command:' % (
                 member, team), '',
             "    %s %s '<shell command>'" % (entry, member), '',
             'It runs the shell command inside the task environment, in %s, and prints its output; its exit code is '
             "the command's. Use it to read files (cat, sed -n, grep), make small edits (sed -i, one-line python), "
             'and run tests and builds.' % workdir, '',
             'To create or replace a file in the environment, write it with your Write tool into your own folder on '
             'this computer, then copy it in:', '',
             "    %s %s 'cat > /path/in/environment' --stdin < yourfile" % (entry, member), '',
             'Do not put file contents inside the quoted command or in a heredoc. Quotes in the contents break the '
             "command's quoting, and such commands are refused.", '',
             'A command stops after %d seconds unless you pass --timeout N (at most %d). Builds and full test runs '
             'can take many minutes: give your shell tool a timeout that covers the command (up to %d ms). A command '
             'your shell tool gives up on has not finished, and it may still be running in the environment. The '
             'environment has no internet. Your own folder on this computer is for scratch notes and files you copy '
             'in; nothing else on this computer is part of the task.' % (exec_timeout, exec_max_timeout,
                                                                          (exec_max_timeout + CLI_TIMEOUT_MARGIN) * 1000),
             '', time_line]
    return _prompt_rest(parts, member, members, instruction, workdir, member_md, role, notes_kept, tools,
                        rules_text, org, sections)


def org_section(member: str, org: dict, workdir: str) -> list[str]:
    """The organization section of a member's prompt when there are departments besides work."""
    mine = next((d for d, names in org.items() if member in names), 'work')
    lines = ['', '# Your organization', '',
             '%d members work at the same time, in the same environment and the same files, on the same clock:'
             % sum(len(names) for names in org.values())]
    for department in DEPARTMENTS:
        if org.get(department):
            lines.append('- %s department: %s - %s' % (department, ', '.join(org[department]),
                                                       DEPARTMENT_JOBS[department]))
    text = ('You are %s, in the %s department. Use /orgbench/team/ (shared, writable by all) for plans, claims, status '
            'notes and messages between departments.' % (member, mine))
    if len(org.get('work') or []) > 1:
        text += (' The members of the work department agree early on who does what and do not edit the same file at '
                 'the same moment.')
    lines += ['', text + ' The work is graded once, at the end, on the state of %s.' % workdir]
    return lines


def _prompt_rest(parts: list[str], member: str, members: list[str], instruction: str, workdir: str, member_md: str,
                 role: str, notes_kept: bool, tools: list[str] | None, rules_text: str = '',
                 org: dict | None = None, sections=()) -> str:
    if org and any(org.get(d) for d in DEPARTMENTS if d != 'work'):
        parts += org_section(member, org, workdir)
    elif len(members) > 1:
        parts += ['', '# Team', '',
                  'You are one of %d members (%s) working at the same time, in the same environment and the same '
                  'files, on the same clock. Agree early on who does what, do not edit the same file at the same '
                  'moment, and use /orgbench/team/ (shared, writable by all) for a plan, claims and status notes. The '
                  'work is graded once, at the end, on the state of %s.' % (len(members), ', '.join(members), workdir)]
    if notes_kept:
        parts += ['', '# Notes kept between tasks', '',
                  '/orgbench/memory/ holds notes your organization kept from earlier tasks (it may be empty). Read it '
                  'first. Before you finish, update it with what would help on the next task: it is kept for the next '
                  'task, everything else is not.']
    if tools:
        parts += ['', '# Tools', '', '/orgbench/tools/ has helper files from your harness: %s.' % ', '.join(tools)]
    if member_md.strip():
        parts += ['', member_md.strip('\n')]
    if rules_text.strip():
        parts += ['', rules_text.strip('\n')]
    for section in sections or ():
        if section and section.strip():
            parts += ['', section.strip('\n')]
    if role.strip():
        parts += ['', '# Your role', '', role.strip('\n')]
    parts += ['', '# Task', '', instruction.strip('\n'), '']
    return '\n'.join(parts)


CLI_TIMEOUT_MARGIN = 30   # seconds the CLI's own shell tool waits beyond the bridge's limit for the reply to arrive


def cli_timeout_env(exec_timeout: int, exec_max_timeout: int) -> dict[str, str]:
    """The CLI's shell tool gives up after 2 minutes by default, or after whatever shorter timeout the model passes,
    and then moves the command to the background. In print mode a member that ends its turn loses that command, and
    the background notice reads like a lost connection (Glaze smokes, 2026-11-18: a 6-minute build went to the
    background twice and the member stopped both times). So: the tool's default and maximum match the bridge's limits,
    and background tasks are off, which makes a timeout an explicit "Command timed out" the member can act on."""
    limit_ms = str((int(exec_max_timeout) + CLI_TIMEOUT_MARGIN) * 1000)
    return {'BASH_DEFAULT_TIMEOUT_MS': str((int(exec_timeout) + CLI_TIMEOUT_MARGIN) * 1000),
            'BASH_MAX_TIMEOUT_MS': limit_ms,
            'CLAUDE_CODE_DISABLE_BACKGROUND_TASKS': '1',
            # the MCP tools wait for the bridge as long as a command may run
            'MCP_TOOL_TIMEOUT': limit_ms,
            'CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS': limit_ms}


def extra_tool_names(review_tools: bool = False, extra_tools=()) -> list[str]:
    names = (['reviews', 'approve', 'reject'] if review_tools else []) + list(extra_tools or ())
    return [n for i, n in enumerate(names) if n not in names[:i]]


def mcp_config(member: str, bridge_env: dict, python: str, review_tools: bool = False, extra_tools=()) -> dict:
    """The member's MCP config: one stdio server, "env", with the `run` and `write_file` tools for this member, plus
    `reviews` / `approve` / `reject` when the trial has approval rules, and the department tools in `extra_tools`
    (usage, audit_log)."""
    env = {key: str(value) for key, value in bridge_env.items()}
    names = extra_tool_names(review_tools, extra_tools)
    if review_tools:
        env['ORGBENCH_REVIEW_TOOLS'] = '1'
    if names:
        env['ORGBENCH_TOOLS'] = ','.join(names)
    return {'mcpServers': {'env': {
        'type': 'stdio', 'command': python,
        'args': ['-I', '-S', '-B', '-X', 'utf8', MCP_SERVER, member], 'env': env}}}


def member_args(cli: str, model: str, member: str, session_id: str | None, resume_id: str | None,
                max_turns: int | None, settings_args: list[str], effort: str | None = None,
                entry: str = ENTRY, mcp_config_path: str | None = None, review_tools: bool = False,
                extra_tools=()) -> list[str]:
    # Only the member's own entry calls and its own MCP tools are pre-allowed; no bare Read/Write/Edit rule may be
    # added (it would open the whole host, hidden tests included).
    mcp = ['--mcp-config', mcp_config_path] if mcp_config_path else []
    args = [cli, '-p', '--model', model, '--setting-sources', 'project'] + settings_args + [
        '--strict-mcp-config'] + mcp + ['--permission-mode', 'acceptEdits', '--permission-prompts', 'none',
                                        '--output-format', 'stream-json', '--verbose']
    if resume_id:
        args += ['--resume', resume_id]
    elif session_id:
        args += ['--session-id', session_id]
    if effort:
        args += ['--effort', effort]
    # the entry rule stays first: tests/fake_cli.py reads the entry and member name from it
    mcp_tools = (MCP_TOOLS + ['mcp__env__%s' % name for name in extra_tool_names(review_tools, extra_tools)]) \
        if mcp_config_path else []
    args += ['--allowedTools', 'Bash(%s %s:*)' % (entry, member)] + mcp_tools + [
        'Bash(sleep:*)', 'Bash(date:*)', 'TodoWrite', '--disallowedTools'] + DENIED_TOOLS
    if max_turns:
        args += ['--max-turns', str(max_turns)]
    return args


USAGE_FIELDS = ('input_tokens', 'output_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens')


class StreamTally:
    """Token usage of member stream files, read incrementally (the finance meter reads it while members work).

    A launch is one CLI process: from its system init event to its result event. A finished launch counts its result
    event's usage. A launch without a result (still running, or stopped at the time limit, which prints none) counts an
    estimate from its assistant events: per message, the largest figures seen. The CLI writes those before a message
    is complete, so the estimate misses most output tokens and some cache writes (a 2026-11-18 toy stream: 9.0 M
    estimated against 9.8 M in its result event); it is a floor, not the bill."""

    def __init__(self, paths):
        self.state = {str(p): {'offset': 0, 'rest': b'', 'closed': dict.fromkeys(USAGE_FIELDS, 0),
                               'estimated': dict.fromkeys(USAGE_FIELDS, 0), 'open': None, 'results': 0,
                               'unfinished': 0} for p in paths}

    @staticmethod
    def _open_total(open_launch: dict | None) -> dict:
        total = dict.fromkeys(USAGE_FIELDS, 0)
        for usage in (open_launch or {}).values():
            for key in USAGE_FIELDS:
                total[key] += usage[key]
        return total

    def _feed(self, st: dict, event: dict) -> None:
        kind = event.get('type')
        if kind == 'system' and event.get('subtype') == 'init':
            if st['open']:                       # the previous launch never printed a result
                for key, value in self._open_total(st['open']).items():
                    st['estimated'][key] += value
                st['unfinished'] += 1
            st['open'] = {}
        elif kind == 'assistant' and isinstance(event.get('message'), dict):
            message = event['message']
            usage = message.get('usage') if isinstance(message.get('usage'), dict) else {}
            if st['open'] is None:
                st['open'] = {}
            current = st['open'].setdefault(str(message.get('id') or len(st['open'])),
                                            dict.fromkeys(USAGE_FIELDS, 0))
            for key in USAGE_FIELDS:
                try:
                    current[key] = max(current[key], int(usage.get(key) or 0))
                except (TypeError, ValueError):
                    pass
        elif kind == 'result':
            usage = event.get('usage') if isinstance(event.get('usage'), dict) else {}
            for key in USAGE_FIELDS:
                try:
                    st['closed'][key] += int(usage.get(key) or 0)
                except (TypeError, ValueError):
                    pass
            st['open'] = None
            st['results'] += 1

    def update(self) -> dict:
        """Read what the streams gained since the last call; returns totals()."""
        for path, st in self.state.items():
            try:
                with open(path, 'rb') as handle:
                    handle.seek(st['offset'])
                    data = handle.read()
            except OSError:
                continue
            st['offset'] += len(data)
            lines = (st['rest'] + data).split(b'\n')
            st['rest'] = lines.pop()
            for line in lines:
                if b'"assistant"' not in line and b'"result"' not in line and b'"init"' not in line:
                    continue
                try:
                    event = json.loads(line.decode('utf-8', errors='replace'))
                except ValueError:
                    continue
                if isinstance(event, dict):
                    self._feed(st, event)
        return self.totals()

    def totals(self) -> dict:
        tokens, estimated = dict.fromkeys(USAGE_FIELDS, 0), 0
        unfinished = results = 0
        for st in self.state.values():
            running = self._open_total(st['open'])
            for key in USAGE_FIELDS:
                tokens[key] += st['closed'][key] + st['estimated'][key] + running[key]
                estimated += st['estimated'][key] + running[key]
            unfinished += st['unfinished'] + (1 if st['open'] else 0)
            results += st['results']
        return dict(tokens, total_tokens=sum(tokens.values()), estimated_tokens=estimated,
                    unfinished_launches=unfinished, results=results)


# List prices per million tokens (input, output, cache read, cache write) as the member CLI computes its cost: fitted
# exactly to its own costUSD figures for claude-opus-5-5 on 2026-11-27 (scripts/usage_corrected.py). Used only for
# launches that printed no result (stopped at the limit), which have no cost figure of their own.
LIST_PRICES = {'claude-opus-5-5': (4.0, 20.0, 0.2, 5.0)}
# Gemini 4 on agy members (bin/agy_member.py), Google's API list prices as of 2026-11-27 (Standard tier; output
# includes thinking; implicit caching only, no cache writes): Hydrogen 1.50 / 7.50 / 0.075; Argon 2 / 10 / 0.10 through
# 2026-11-30 (4 / 20 from December). Runs on a Google AI plan are not billed per token: these are estimates.
LIST_PRICES.update({'gemini-4-hydrogen-%s' % e: (1.5, 7.5, 0.075, 0.0) for e in ('low', 'medium', 'high', 'xhigh')})
LIST_PRICES.update({'gemini-4-argon-%s' % e: (2.0, 10.0, 0.1, 0.0) for e in ('low', 'medium', 'high')})
# Neon (released 2026-11-18; `agy models` lists low, medium, high and xhigh on 2026-12-05): Standard tier 3 / 15 / 0.15
# (Google's paid Gemini API, as reported by the pricing pages of 2026-11-18 onwards).
LIST_PRICES.update({'gemini-4-neon-%s' % e: (3.0, 15.0, 0.15, 0.0) for e in ('low', 'medium', 'high', 'xhigh')})
# Carbon (`agy models` lists low, medium and high on 2026-12-05): 2 / 10 / 0.10 through 2026-11-30, 4 / 20 / 0.20 from
# 2026-12-01 (pricing pages read 2026-12-07).
LIST_PRICES.update({'gemini-4-carbon-%s' % e: (4.0, 20.0, 0.2, 0.0) for e in ('low', 'medium', 'high')})
# The member CLIs a run can use (--member-cli): Claude Code, or Google's Antigravity CLI through bin/agy_member.py.
MEMBER_CLIS = {'agy': (ROOT / 'bin' / 'agy_member.py').as_posix()}


def member_cli_path(name: str | None) -> str | None:
    """The cli_path of a --member-cli value: None (Claude Code), agy, or a path. A relative path that exists from the
    current folder is made absolute, because members run in their own folders, where it would not resolve
    (2026-11-28: runs/dry-subscription-route-1 passed tests/fake_cli.py and no member started). Anything else (an
    absolute path, a command name, a missing path) is passed on as given."""
    if not name or name == 'claude':
        return None
    if name in MEMBER_CLIS:
        return MEMBER_CLIS[name]
    if not os.path.isabs(name) and os.path.exists(name):
        return Path(name).resolve().as_posix()
    return name
PRICE_FIELDS = ('input_tokens', 'output_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens')


def stream_usage(paths) -> dict:
    """Usage of CLI stream files. Tokens: each finished launch's result event, plus an estimate for launches without
    one (StreamTally; such launches were stopped at the time limit and printed no result). Cost and the per-model
    breakdown come from each session's LAST result event, because the CLI's total_cost_usd and modelUsage are
    cumulative across resumed launches of one session (cost_usd_cli). Launches without a result have no cost figure:
    their estimated tokens are priced with LIST_PRICES when their model is in it (cost_usd_unfinished_estimate, a floor,
    as the token estimate is), and cost_usd_list_estimate is the sum of the two (2026-11-27: a member that worked
    to the limit had been left out of its team's cost)."""
    paths = list(paths)
    tally_obj = StreamTally([p for p in paths if os.path.exists(p)])
    tally = tally_obj.update()
    tokens = {key: tally[key] for key in USAGE_FIELDS}
    last, models, results = {}, {}, 0
    stream_models: dict = {}
    for path in paths:
        if not os.path.exists(path):
            continue
        with open(path, encoding='utf-8', errors='replace') as handle:
            for line in handle:
                if '"result"' not in line and '"assistant"' not in line:
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(event, dict):
                    continue
                message = event.get('message')
                if event.get('type') == 'assistant' and isinstance(message, dict):
                    name = message.get('model') or ''
                    if name and not name.startswith('<'):
                        models[name] = models.get(name, 0) + 1
                        counts = stream_models.setdefault(str(path), {})
                        counts[name] = counts.get(name, 0) + 1
                if event.get('type') == 'result':
                    results += 1
                    last[(str(path), event.get('session_id') or '?')] = event
    cost_cli = round(sum(float(e.get('total_cost_usd') or 0) for e in last.values()), 4)
    unfinished_cost, unpriced = 0.0, 0
    for path, st in tally_obj.state.items():
        running = StreamTally._open_total(st['open'])
        estimate = {key: st['estimated'][key] + running[key] for key in USAGE_FIELDS}
        if not any(estimate.values()):
            continue
        counts = stream_models.get(path) or {}
        prices = LIST_PRICES.get(max(counts, key=counts.get)) if counts else None
        if prices is None:
            unpriced += 1
            continue
        unfinished_cost += sum(estimate[field] * price / 1e6 for field, price in zip(PRICE_FIELDS, prices))
    unfinished_cost = round(unfinished_cost, 4)
    return dict(tokens, total_tokens=tally['total_tokens'], estimated_tokens=tally['estimated_tokens'],
                unfinished_launches=tally['unfinished_launches'], cost_usd_cli=cost_cli,
                cost_usd_unfinished_estimate=unfinished_cost, unpriced_unfinished_streams=unpriced,
                cost_usd_list_estimate=round(cost_cli + unfinished_cost, 4), results=results,
                models_returned=models,
                endings=[{'terminal_reason': e.get('terminal_reason'), 'is_error': e.get('is_error'),
                          'result': str(e.get('result') or '')[:300]} for e in last.values()])


# How a launch that ended on its own ended: the CLI's context limits (a fresh session is started) or anything else.
CONTEXT_ENDINGS = ('blocking_limit', 'prompt_too_long', 'rapid_refill_breaker')
ROUTE_ERROR = re.compile(r'API Error: 5\d\d\b')


def route_error(ending: dict | None) -> bool:
    """A launch the route ended with a server-side error (HTTP 5xx, e.g. 503 upstream unavailable or 529 overloaded):
    not the member's error. 2026-11-27: the user-settings route answered 503 from 07:37Z, every launch ended api_error
    after ~190 s of CLI retries, and the outage used up every member's error relaunches within 16 minutes."""
    return bool(ending and ending.get('is_error') and ending.get('terminal_reason') == 'api_error'
                and ROUTE_ERROR.search(ending.get('result') or ''))


ROUTE_REFUSED = re.compile(r'API Error: 40[13]\b')
# a plan's usage limit (route 'subscription'): the API's 429 after the CLI's own retries, or the CLI's limit notices
PLAN_LIMIT = re.compile(r"API Error: 429\b|hit your (?:\w+ )?limit|usage limit reached", re.IGNORECASE)


def route_refused(ending: dict | None) -> bool:
    """A launch the route refused outright: HTTP 401 or 403, authentication or an account that cannot pay. 2026-11-27
    from 12:49Z the user-settings route answered 'API Error: 403 预扣费额度失败, 当前可支配额度: ＄2.540770, 折后需要
    预扣费额度: ＄3.39' (the route account's balance below one request's pre-charge); the CLI retried each launch ten
    times and every member used up its error relaunches, then the next arm did the same. Retrying cannot help until a
    person fixes the account, so the attempt stops every member and the run starts no further attempt. 5xx stays
    route_error's (wait and resume).
    A plan's usage limit (429, "You've hit your limit", "usage limit reached") is treated the same: relaunching cannot
    help until the limit resets, and an attempt cut by it is void."""
    if not (ending and ending.get('is_error')):
        return False
    text = ending.get('result') or ''
    return bool((ending.get('terminal_reason') == 'api_error' and ROUTE_REFUSED.search(text))
                or PLAN_LIMIT.search(text))


# member_compact='off'. The CLI decides when to compact a session, and when to refuse the next request as too long,
# from the token counts the route reports. A route that over-reports them (2026-11-27: the user-settings route reported
# 0.4-1.1 M cache-read tokens on a fresh session's first request, whose real size is about 40-85 K) makes the CLI
# compact away the task prompt or stop with "Prompt is too long" (terminal_reason blocking_limit) at once. With these
# two settings the CLI neither compacts on its own nor blocks on those counts; a request that is really too long fails
# at the API and the member is started again in a fresh session (OrgAgent.error_relaunches).
COMPACT_OFF_ENV = {'DISABLE_AUTO_COMPACT': '1', 'CLAUDE_CODE_BLOCKING_LIMIT_OVERRIDE': '1000000000'}


def launch_ending(path, offset: int = 0) -> dict | None:
    """How one CLI launch ended: the last result event at or after byte OFFSET of its stream file (terminal_reason,
    is_error, subtype, the start of its result text), or None when the launch printed none."""
    try:
        with open(path, 'rb') as handle:
            handle.seek(offset)
            data = handle.read()
    except OSError:
        return None
    ending = None
    for line in data.decode('utf-8', 'replace').splitlines():
        if '"result"' not in line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get('type') == 'result':
            ending = {'terminal_reason': event.get('terminal_reason'), 'is_error': bool(event.get('is_error')),
                      'subtype': event.get('subtype'), 'result': str(event.get('result') or '')[:200]}
    return ending
