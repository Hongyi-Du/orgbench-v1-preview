"""A member CLI on Google's Antigravity CLI (`agy`) for OrgAgent.

OrgAgent starts a member as `claude -p ...` with Claude Code's flags, writes the prompt to stdin and reads Claude Code's
stream-json from stdout. This script takes that same command line, runs `agy` (signed in with the Antigravity app's
account, your Google AI plan) and writes Claude-style stream-json, so the agent's timing, continuation,
relaunch, done-owner, route-stop and usage code works unchanged. Run with `--member-cli agy`.

What a member can do (the reach of a Claude member):
- the task environment through the `env` MCP server of its --mcp-config (run, write_file, and any extra tools), loaded
  as the workspace's .agents/mcp_config.json and allowed by the rule mcp(env/*);
- wait and finish.
It has no file tools on this computer. Until 2026-12-12 it had agy's own (view_file, write_to_file, ...) for its folder,
and used them now and then on the task's paths ("/workspace/compile.sh"): print mode cannot ask for that permission, so
it ended the session, and after five such endings the member was gone (ProgramBench bedtools2 after two minutes; before
that 4 of 48 Terminal-Bench members). Only the improver role keeps them, for the harness repository it edits.
Not: host files, host commands, web search and URL reading, the browser, subagents, notebooks, images, workflows, messages,
plugins. These go through a workspace custom agent (`--agent member`) whose `tools:` lists only the tools above: on
2026-11-27 permission rules alone left search_web and subagents working.
Isolation: HOME / USERPROFILE point to a folder of the member's own next to its workspace, so your own Antigravity
configuration (plugins, global MCP servers, hooks, agents, knowledge) is not loaded; the sign-in comes from the OS
keyring and still works there. agy and its MCP server run in a Windows job object that is killed with this process,
so a member the agent stops (terminate, at the time limit or on DONE) leaves nothing running.

Sessions: OrgAgent names sessions itself (--session-id / --resume); agy names its conversations. The map is kept in
<home>/sessions.json with each session's cumulative list-price cost: Claude Code's total_cost_usd is cumulative over a
session's launches and the agent reads it that way; the usage of a launch's result event is that launch's own. agy's
result event gives the usage of the whole conversation so far, so the launch's own is the difference to the last one.
Until 2026-12-12 the totals themselves were added up: costs and tokens of resumed sessions from before are too high
(a run with 14 launches: $36 instead of $5); single launches were right.

Errors: a result whose status is not SUCCESS ends with is_error. Quota or rate limits read 'API Error: 429 ...' and
authentication 'API Error: 401 ...' (members.route_refused: every member and the run stop), server-side unavailability
'API Error: 503 ...' (members.route_error: wait and resume), a context that is too long terminal_reason
'prompt_too_long' (the agent starts a fresh session).

Usage: as `claude -p` (only --model, --effort, --mcp-config, --session-id and --resume are read). ORGBENCH_AGY names
the agy executable (default %LOCALAPPDATA%/agy/bin/agy.exe); a .py path runs with this Python (tests/fake_agy.py).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from orgbench_preview.members import LIST_PRICES, PRICE_FIELDS  # noqa: E402  (stdlib-only module)

AGENT_NAME = 'member'
AGENT_TOOLS = ['wait', 'finish']            # besides the MCP tools, which agy adds by itself
AGENT_PROMPT = ('You are an agent for software engineering tasks, working on your own: nobody will answer questions '
                'while you work, so decide and act. Use the tools available to you to do what the user asks. The '
                "task's environment, with all of its files, is reached through the MCP tools of the server `env` and "
                'in no other way.')
# ORGBENCH_AGY_ROLE=improver (set by orgbench_preview.improver for --improver-cli agy): the improver of a harness. Its
# workspace is the harness repository; it gets the file tools there and nothing else (no MCP server, no commands, so
# no git: the runner commits its edits with the message it writes to COMMIT_MESSAGE.txt).
ROLES = {
    'member': {'name': AGENT_NAME, 'tools': AGENT_TOOLS, 'prompt': AGENT_PROMPT,
               'description': 'A member of a software team working on a coding task through the environment tools.'},
    'improver': {'name': 'improver',
                 'tools': ['view_file', 'list_dir', 'find_by_name', 'grep_search', 'write_to_file',
                           'replace_file_content', 'multi_replace_file_content', 'finish'],
                 'prompt': ('You improve a coding harness, working on your own: nobody will answer questions while you '
                            'work, so decide and act. This folder is the harness repository; your file tools reach '
                            'only this folder, and you cannot run commands. Do what the user asks.'),
                 'description': 'The improver of a coding harness, editing the harness repository with file tools.'},
    # scripts/part_list.py and its relatives: reads the files it was given in its folder and answers; writes nothing
    'reader': {'name': 'reader', 'tools': ['view_file', 'list_dir', 'find_by_name', 'grep_search', 'finish'],
               'prompt': ('You answer a question about the files in this folder, working on your own: nobody will answer '
                          'questions while you work. Your file tools reach only this folder, and you cannot write files '
                          'or run commands. Read what you need and reply with the answer the user asks for.'),
               'description': 'Reads the files of its folder and answers a question about them.'},
}
EFFORTS = ('low', 'medium', 'high', 'xhigh', 'max')


def role() -> dict:
    return ROLES.get(os.environ.get('ORGBENCH_AGY_ROLE') or 'member', ROLES['member'])

LIMIT = re.compile(r'quota|rate.?limit|resource.?exhausted|too many requests|\b429\b|usage limit|limit (?:reached|'
                   r'exceeded)', re.IGNORECASE)
AUTH = re.compile(r'unauthenticated|authentication required|not signed in|please sign in|login required|\b40[13]\b|'
                  r'permission.?denied', re.IGNORECASE)
CONTEXT = re.compile(r'context (?:window|length)|prompt is too long|too many tokens|maximum context|token limit',
                     re.IGNORECASE)
SERVER = re.compile(r'\bUNAVAILABLE\b|\b50[0234]\b|internal server error|\bINTERNAL\b|overloaded|DEADLINE_EXCEEDED|'
                    r'service unavailable', re.IGNORECASE)
# agy's print mode cannot ask for a permission: it denies the tool, prints this on stderr, and ends the session with
# status SUCCESS and no answer (2026-12-07: every write of the shed smoke's Carbon improver; 4 of 48 Neon members in
# the Terminal-Bench calibration). Such a launch was cut short, it did not finish.
DENIED = re.compile(r'[^\n]*\bauto-denied\b[^\n]*')


def classify(text: str) -> tuple[str, str]:
    """(terminal_reason, result text) of a failed launch, in the words the agent's stop rules read."""
    text = (text or 'agy ended with an error').strip()
    if LIMIT.search(text):
        return 'api_error', 'API Error: 429 ' + text
    if CONTEXT.search(text):
        return 'prompt_too_long', text
    if AUTH.search(text):
        return 'api_error', 'API Error: 401 ' + text
    if SERVER.search(text):
        return 'api_error', 'API Error: 503 ' + text
    return 'agy_error', text


def model_slug(model: str, effort: str | None) -> str:
    """agy's model ids carry the effort (gemini-4-hydrogen-xhigh); a bare id takes --effort as its suffix."""
    if effort and model.rsplit('-', 1)[-1] not in EFFORTS:
        return '%s-%s' % (model, effort)
    return model


def price(model: str) -> tuple | None:
    return LIST_PRICES.get(model)


def cost(model: str, usage: dict) -> float | None:
    prices = price(model)
    if prices is None:
        return None
    return sum(float(usage.get(field) or 0) * p / 1e6 for field, p in zip(PRICE_FIELDS, prices))


def claude_usage(usage: dict | None) -> dict:
    """agy usage -> Claude Code usage. agy: input_tokens (not cached), output_tokens (thinking included),
    thinking_tokens, cache_read_tokens (separate from input)."""
    usage = usage or {}
    return {'input_tokens': int(usage.get('input_tokens') or 0), 'output_tokens': int(usage.get('output_tokens') or 0),
            'cache_read_input_tokens': int(usage.get('cache_read_tokens') or 0), 'cache_creation_input_tokens': 0,
            'thinking_tokens': int(usage.get('thinking_tokens') or 0)}


def parse(argv: list[str]) -> dict:
    opts = {'model': None, 'effort': None, 'mcp_config': None, 'session_id': None, 'resume': None}
    names = {'--model': 'model', '--effort': 'effort', '--mcp-config': 'mcp_config', '--session-id': 'session_id',
             '--resume': 'resume'}
    for index, arg in enumerate(argv):
        if arg in names and index + 1 < len(argv):
            opts[names[arg]] = argv[index + 1]
    if not opts['model']:
        raise SystemExit('agy_member: --model is required')
    return opts


def agy_command() -> list[str]:
    exe = os.environ.get('ORGBENCH_AGY') or os.path.join(os.environ.get('LOCALAPPDATA', ''), 'agy', 'bin', 'agy.exe')
    if exe.endswith('.py'):
        return [sys.executable, '-I', '-S', '-B', '-X', 'utf8', exe]
    return [exe]


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding='utf-8')
    os.replace(temp, path)


def prepare(workspace: Path, home: Path, mcp_config: str | None) -> Path:
    """The workspace's MCP config and custom agent, and the session's settings file (in the member's home, outside
    the workspace); returns the settings path."""
    servers = {}
    if mcp_config:
        data = json.loads(Path(mcp_config).read_text(encoding='utf-8'))
        for name, server in (data.get('mcpServers') or {}).items():
            servers[name] = {k: v for k, v in server.items() if k in ('command', 'args', 'env', 'cwd')}
    write_json(workspace / '.agents' / 'mcp_config.json', {'mcpServers': servers})
    current = role()
    agent = ['---', 'name: %s' % current['name'], 'description: %s' % current['description'],
             'tools:'] + ['  - %s' % tool for tool in current['tools']] + [
        'mainAgent: true', 'subagent: false', 'model: inherit', 'commandExecutionPolicy: off', '---',
        current['prompt'], '']
    path = workspace / '.agents' / 'agents' / current['name'] / 'agent.md'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('\n'.join(agent), encoding='utf-8')
    tasks = (ROOT / 'tasks').as_posix()
    # The improver's writes in its folder, the harness repository it edits, are allowed explicitly: print mode cannot
    # ask, and a write without an allow rule was denied and ended the session (2026-12-07). A member has no file tools.
    settings = {'allowNonWorkspaceAccess': False, 'disableSlashCommands': True,
                'permissions': {'allow': ['mcp(%s/*)' % name for name in servers] +
                                         (['write_file(%s)' % workspace.as_posix()]
                                          if 'write_to_file' in current['tools'] else []),
                                'deny': ['command(*)', 'read_url(*)', 'execute_url(*)', 'download_url(*)',
                                         'read_file(%s)' % tasks, 'write_file(%s)' % tasks]}}
    settings_path = home / 'agy-settings.json'
    write_json(settings_path, settings)
    return settings_path


def kill_with_me() -> None:
    """Put this process (and so every process it starts) into a job that is killed when this process ends."""
    if os.name != 'nt':
        return
    try:
        import ctypes
        from ctypes import wintypes

        class Basic(ctypes.Structure):
            _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64), ('PerJobUserTimeLimit', ctypes.c_int64),
                        ('LimitFlags', wintypes.DWORD), ('MinimumWorkingSetSize', ctypes.c_size_t),
                        ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', wintypes.DWORD),
                        ('Affinity', ctypes.c_size_t), ('PriorityClass', wintypes.DWORD),
                        ('SchedulingClass', wintypes.DWORD)]

        class Io(ctypes.Structure):
            _fields_ = [(name, ctypes.c_ulonglong) for name in (
                'ReadOperationCount', 'WriteOperationCount', 'OtherOperationCount', 'ReadTransferCount',
                'WriteTransferCount', 'OtherTransferCount')]

        class Extended(ctypes.Structure):
            _fields_ = [('BasicLimitInformation', Basic), ('IoInfo', Io), ('ProcessMemoryLimit', ctypes.c_size_t),
                        ('JobMemoryLimit', ctypes.c_size_t), ('PeakProcessMemoryUsed', ctypes.c_size_t),
                        ('PeakJobMemoryUsed', ctypes.c_size_t)]

        kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
        # handles are 64-bit: without these declarations ctypes passes them as 32-bit ints
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.GetCurrentProcess.argtypes = []
        kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        kernel32.SetInformationJobObject.restype = wintypes.BOOL
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            raise OSError(ctypes.get_last_error())
        info = Extended()
        info.BasicLimitInformation.LimitFlags = 0x2000          # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not kernel32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
            raise OSError(ctypes.get_last_error())
        if not kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess()):
            raise OSError(ctypes.get_last_error())
        kill_with_me.job = job                                  # the handle lives as long as this process
    except Exception as error:                                  # never stop a member over this
        sys.stderr.write('agy_member: no kill-on-close job (%s)\n' % error)


class Translator:
    """agy stream-json events -> Claude Code stream-json lines on stdout."""

    def __init__(self, session: str, model: str, out):
        self.session, self.model, self.out = session, model, out
        self.texts: dict = {}
        self.conversation = None
        self.result = None
        self.steps = 0
        self.usage = {key: 0 for key in ('input_tokens', 'output_tokens', 'thinking_tokens', 'cache_read_tokens')}

    def emit(self, event: dict) -> None:
        self.out.write((json.dumps(event, ensure_ascii=False) + '\n').encode('utf-8'))
        self.out.flush()

    def feed(self, event: dict) -> None:
        kind = event.get('event')
        if kind == 'init':
            self.conversation = event.get('conversation_id') or self.conversation
            init = event.get('init') or {}
            self.emit({'type': 'system', 'subtype': 'agy_init', 'session_id': self.session,
                       'agy_conversation_id': self.conversation, 'model': init.get('model'),
                       'agent': init.get('agent'), 'permission_mode': init.get('permission_mode')})
        elif kind == 'step_update':
            step = event.get('step_update') or {}
            self.conversation = step.get('conversation_id') or self.conversation
            index = step.get('step_index')
            if step.get('text_delta'):
                self.texts[index] = self.texts.get(index, '') + step['text_delta']
            if step.get('state') != 'DONE':
                return
            message_id = '%s:%s' % (self.conversation, index)
            if step.get('step_type') == 'agent_response':
                usage = step.get('usage') or {}
                for key in self.usage:
                    self.usage[key] += int(usage.get(key) or 0)
                self.steps += 1
                self.emit({'type': 'assistant', 'session_id': self.session, 'message': {
                    'id': message_id, 'role': 'assistant', 'model': self.model,
                    'content': [{'type': 'text', 'text': self.texts.pop(index, '')}],
                    'usage': claude_usage(usage)}})
            elif step.get('step_type') == 'tool':
                info = step.get('tool_info') or {}
                name = step.get('tool_name') or info.get('name')
                self.emit({'type': 'assistant', 'session_id': self.session, 'message': {
                    'id': message_id, 'role': 'assistant', 'model': self.model,
                    'content': [{'type': 'tool_use', 'id': message_id, 'name': name,
                                 'input': info.get('parameters')}]}})
                error = info.get('error')
                self.emit({'type': 'user', 'session_id': self.session, 'message': {'role': 'user', 'content': [{
                    'type': 'tool_result', 'tool_use_id': message_id, 'is_error': bool(error),
                    'content': json.dumps(error, ensure_ascii=False) if error else str(info.get('output') or '')}]}})
        elif kind == 'result':
            self.result = event.get('result') or {}
            self.conversation = self.result.get('conversation_id') or self.conversation


def main(argv: list[str]) -> int:
    opts = parse(argv)
    model = model_slug(opts['model'], opts['effort'])
    workspace = Path.cwd().resolve()
    home = workspace.parent / ('.agy-home-%s' % workspace.name)
    home.mkdir(parents=True, exist_ok=True)
    sessions_path = home / 'sessions.json'
    sessions = json.loads(sessions_path.read_text(encoding='utf-8')) if sessions_path.exists() else {}
    session = opts['resume'] or opts['session_id'] or str(uuid.uuid4())
    known = sessions.get(session) or {}
    conversation = known.get('conversation') if opts['resume'] else None
    settings_path = prepare(workspace, home, opts['mcp_config'])
    prompt = sys.stdin.buffer.read().decode('utf-8', 'replace')
    out = sys.stdout.buffer
    translator = Translator(session, model, out)
    started = time.time()
    current = role()
    translator.emit({'type': 'system', 'subtype': 'init', 'session_id': session, 'model': model,
                     'cwd': str(workspace), 'tools': current['tools'] + (
                         ['call_mcp_tool'] if current['name'] == AGENT_NAME else []), 'apiKeySource': 'agy',
                     'resumed_conversation': conversation, 'agy_agent': current['name']})
    env = {key: value for key, value in os.environ.items() if not key.startswith(('ANTHROPIC_', 'CLAUDE_'))}
    env.update(USERPROFILE=str(home), HOME=str(home), AGY_CLI_DISABLE_AUTO_UPDATE='true')
    args = agy_command() + ['--input-format', 'stream-json', '--output-format', 'stream-json', '--model', model,
                            '--agent', current['name'], '--settings', settings_path.as_posix()]
    if conversation:
        args += ['--conversation', conversation]
    kill_with_me()
    proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            cwd=str(workspace), env=env)
    stderr_tail: list[bytes] = []

    def drain() -> None:
        for line in proc.stderr:
            sys.stderr.buffer.write(line)
            sys.stderr.buffer.flush()
            stderr_tail.append(line)
            del stderr_tail[:-40]

    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    proc.stdin.write((json.dumps({'event': 'user', 'message': {'content': prompt}}, ensure_ascii=False) + '\n')
                     .encode('utf-8'))
    proc.stdin.close()
    for raw in proc.stdout:
        try:
            event = json.loads(raw.decode('utf-8', 'replace'))
        except ValueError:
            continue
        if isinstance(event, dict):
            translator.feed(event)
            if translator.conversation and sessions.get(session, {}).get('conversation') != translator.conversation:
                sessions[session] = dict(sessions.get(session) or {}, conversation=translator.conversation)
                write_json(sessions_path, sessions)
    code = proc.wait()
    reader.join(timeout=5)
    result = translator.result
    record = dict(sessions.get(session) or {})
    before = record.get('agy_usage') or {}
    usage = dict(translator.usage)                    # the launch's steps; what is left when agy gave no result
    so_far = {key: int(before.get(key) or 0) + int(value or 0) for key, value in usage.items()}
    if result and result.get('usage'):
        so_far = {key: int(result['usage'].get(key) or 0) for key in usage}
        own = {key: so_far[key] - int(before.get(key) or 0) for key in usage}
        usage = own if min(own.values()) >= 0 else so_far       # smaller than before: agy counted from the start again
    launch_cost = cost(model, claude_usage(usage)) or 0.0
    record.update(conversation=translator.conversation or record.get('conversation'), agy_usage=so_far,
                  cost_usd=round(float(record.get('cost_usd') or 0) + launch_cost, 6),
                  launches=int(record.get('launches') or 0) + 1)
    sessions[session] = record
    write_json(sessions_path, sessions)
    status = (result or {}).get('status')
    tail = b''.join(stderr_tail).decode('utf-8', 'replace')
    denied = DENIED.search(tail)
    if denied:
        reason, text, is_error = 'permission_denied', denied.group(0).strip()[:600], True
    elif status == 'SUCCESS':
        reason, text, is_error = None, str(result.get('response') or ''), False
    else:
        error = (result or {}).get('error')
        detail = error.get('message') if isinstance(error, dict) else error
        found = re.search(r'AGY_ERROR: (\{.*\})', tail)
        if not detail and found:
            try:
                parsed = json.loads(found.group(1))
                detail = '%s (%s)' % (parsed.get('short_error'), parsed.get('status'))
            except ValueError:
                detail = None
        detail = detail or tail.strip()[-600:] or ('agy exited %s without a result' % code)
        if result is None:
            reason, text = 'agy_no_result', 'agy exited %s without a result: %s' % (code, detail)
            if LIMIT.search(detail) or AUTH.search(detail) or SERVER.search(detail):
                reason, text = classify(detail)
        else:
            reason, text = classify('%s: %s' % (status, detail))
        is_error = True
    translator.emit({'type': 'result', 'subtype': 'success' if not is_error else 'error_during_execution',
                     'is_error': is_error, 'terminal_reason': reason, 'result': text, 'session_id': session,
                     'num_turns': (result or {}).get('num_turns'), 'duration_ms': int((time.time() - started) * 1000),
                     'usage': claude_usage(usage), 'total_cost_usd': record['cost_usd'],
                     'agy': {'status': status, 'conversation_id': translator.conversation, 'exit_code': code,
                             'usage': usage, 'launch_cost_usd': round(launch_cost, 6),
                             'price_known': price(model) is not None}})
    return 0 if not is_error else (code or 1)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
