"""A stand-in for Google's Antigravity CLI (agy) in its print mode with stream-json in and out, for
tests/test_agy_member.py: no model, no network. It reads one {"event": "user", ...} line from stdin, records how it
was called (FAKE_AGY_LOG, one JSON line per call: args, cwd, USERPROFILE, the workspace files) and prints agy's
events: init, the user step, one tool step, one agent_response step with usage, and a result.
Markers in the prompt choose a scenario:
  FAKE-AGY-ERROR: <text>   the result has status ERROR and error {"message": <text>}
  FAKE-AGY-CRASH           exit 3 after init, no result (stderr carries an AGY_ERROR line)
  FAKE-AGY-SLOW            write its PID to FAKE_AGY_PID, then sleep 120 s before the result
  FAKE-AGY-EDIT            (an improver) append a line to member.md in its folder and write COMMIT_MESSAGE.txt
  FAKE-AGY-EDIT-NOMSG      (an improver) append the line, write no message
  FAKE-AGY-WRITE           (a member) write notes.txt in its own folder
  FAKE-AGY-WRITE-OUTSIDE   write outside.txt in the folder above its own
File writes follow agy's print mode (seen 2026-12-07): it cannot ask for a permission, so a write is made only when an
allow rule write_file(<path>) in --settings names the file or a folder above it. Otherwise nothing is written, agy
prints its auto-deny line on stderr, ends the session with status SUCCESS and no answer, and exits 0.
"""
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path

STEP_USAGE = {'input_tokens': 1000, 'output_tokens': 100, 'thinking_tokens': 60, 'cache_read_tokens': 2000,
              'total_tokens': 1100}
# agy's own words when print mode denied a write (seen 2026-12-07)
DENIED_LINE = ('jetski: no output produced \u2014 a tool required the "write_file" permission that headless mode cannot '
               'prompt for, so it was auto-denied. Add an allow-rule under permissions.allow in settings.json (e.g. '
               'write_file(<target>)). Alternatively, re-run with --dangerously-skip-permissions to auto-approve all '
               'tools.')


def write_allowed(settings, target):
    """True when an allow rule write_file(<path>) names the target or a folder above it."""
    rules = ((settings or {}).get('permissions') or {}).get('allow') or []
    target = Path(target).resolve()
    for rule in rules:
        found = re.fullmatch(r'write_file\((.+)\)', rule)
        if found:
            base = Path(found.group(1)).resolve()
            if target == base or base in target.parents:
                return True
    return False


def option(argv, name):
    return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else None


def emit(event):
    sys.stdout.write(json.dumps(event) + '\n')
    sys.stdout.flush()


def main():
    argv = sys.argv[1:]
    line = sys.stdin.readline()
    prompt = (json.loads(line).get('message') or {}).get('content', '') if line.strip() else ''
    conversation = option(argv, '--conversation') or str(uuid.uuid4())
    cwd = Path.cwd()
    agents = cwd / '.agents'
    log = os.environ.get('FAKE_AGY_LOG')
    settings = option(argv, '--settings')
    settings_data = json.loads(Path(settings).read_text(encoding='utf-8')) if settings else None
    if log:
        with open(log, 'a', encoding='utf-8') as handle:
            handle.write(json.dumps({
                'args': argv, 'cwd': str(cwd), 'userprofile': os.environ.get('USERPROFILE'),
                'home': os.environ.get('HOME'), 'prompt': prompt,
                'auto_update_off': os.environ.get('AGY_CLI_DISABLE_AUTO_UPDATE'),
                'anthropic_vars': sorted(k for k in os.environ if k.startswith(('ANTHROPIC_', 'CLAUDE_'))),
                'mcp_config': json.loads((agents / 'mcp_config.json').read_text(encoding='utf-8'))
                if (agents / 'mcp_config.json').exists() else None,
                'agent_md': (agents / 'agents' / 'member' / 'agent.md').read_text(encoding='utf-8')
                if (agents / 'agents' / 'member' / 'agent.md').exists() else None,
                'agents': {p.parent.name: p.read_text(encoding='utf-8')
                           for p in sorted((agents / 'agents').glob('*/agent.md'))},
                'role': os.environ.get('ORGBENCH_AGY_ROLE'),
                'settings': settings_data}) + '\n')
    # agy's result carries the usage of the whole conversation, not of this launch (seen 2026-12-12 over 14 launches:
    # every total equals the sum of all steps so far)
    launches = 1
    if log and '--conversation' in argv:
        calls = [json.loads(x)['args'] for x in Path(log).read_text(encoding='utf-8').splitlines()]
        launches += sum(option(a, '--conversation') == conversation for a in calls)
    so_far = {key: value * launches for key, value in STEP_USAGE.items()}
    writes = []
    if 'FAKE-AGY-EDIT' in prompt:
        writes.append(cwd / 'member.md')
        if 'FAKE-AGY-EDIT-NOMSG' not in prompt:
            writes.append(cwd / 'COMMIT_MESSAGE.txt')
    if 'FAKE-AGY-WRITE-OUTSIDE' in prompt:
        writes.append(cwd.parent / 'outside.txt')
    elif 'FAKE-AGY-WRITE' in prompt:
        writes.append(cwd / 'notes.txt')
    emit({'event': 'init', 'conversation_id': conversation,
          'init': {'model': option(argv, '--model'), 'agent': option(argv, '--agent'), 'cwd': str(cwd),
                   'tools': ['call_mcp_tool', 'view_file'], 'permission_mode': 'request-review'}})
    emit({'event': 'step_update', 'step_update': {'conversation_id': conversation, 'step_index': 0, 'state': 'DONE',
                                                  'step_type': 'user_input'}})
    if not all(write_allowed(settings_data, path) for path in writes):
        emit({'event': 'step_update', 'step_update': {
            'conversation_id': conversation, 'step_index': 1, 'state': 'DONE', 'step_type': 'tool',
            'tool_name': 'write_to_file', 'tool_info': {'name': 'write_to_file', 'parameters': {
                'TargetFile': str(writes[0])}, 'output': ''}}})
        sys.stderr.write(DENIED_LINE + '\n')
        sys.stderr.flush()
        emit({'event': 'result', 'result': {'conversation_id': conversation, 'status': 'SUCCESS', 'response': '',
                                            'num_turns': 1, 'duration_seconds': 0.1, 'usage': so_far}})
        return
    for path in writes:
        if path.name == 'member.md':
            with path.open('a', encoding='utf-8', newline='\n') as handle:
                handle.write('- fake improver: test after every change\n')
        elif path.name == 'COMMIT_MESSAGE.txt':
            path.write_text('fake improver: one line added to member.md\n', encoding='utf-8')
        else:
            path.write_text('fake note\n', encoding='utf-8')
    if 'FAKE-AGY-CRASH' in prompt:
        sys.stderr.write('AGY_ERROR: {"short_error":"failed to construct executor","status":"UNKNOWN",'
                         '"error_code":2}\n')
        sys.exit(3)
    if 'FAKE-AGY-SLOW' in prompt:
        Path(os.environ['FAKE_AGY_PID']).write_text(str(os.getpid()), encoding='utf-8')
        time.sleep(120)
    emit({'event': 'step_update', 'step_update': {
        'conversation_id': conversation, 'step_index': 1, 'state': 'DONE', 'step_type': 'tool',
        'tool_name': 'call_mcp_tool', 'tool_info': {'name': 'call_mcp_tool', 'parameters': {
            'ServerName': 'env', 'ToolName': 'run', 'Arguments': {'command': 'ls'}}, 'output': 'a.txt'}}})
    emit({'event': 'step_update', 'step_update': {'conversation_id': conversation, 'step_index': 2,
                                                  'state': 'ACTIVE', 'step_type': 'agent_response',
                                                  'text_delta': 'Done'}})
    emit({'event': 'step_update', 'step_update': {'conversation_id': conversation, 'step_index': 2, 'state': 'DONE',
                                                  'step_type': 'agent_response', 'text_delta': '.\n',
                                                  'usage': STEP_USAGE}})
    error = re.search(r'FAKE-AGY-ERROR: (.+)', prompt)
    if error:
        emit({'event': 'result', 'result': {'conversation_id': conversation, 'status': 'ERROR', 'response': '',
                                            'error': {'message': error.group(1).strip()}, 'num_turns': 1,
                                            'usage': so_far}})
        return
    emit({'event': 'result', 'result': {'conversation_id': conversation, 'status': 'SUCCESS', 'response': 'Done.\n',
                                        'num_turns': 1, 'duration_seconds': 0.1, 'usage': so_far}})


if __name__ == '__main__':
    main()
