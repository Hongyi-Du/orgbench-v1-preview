"""Stand-in for the member CLI in offline tests (no model). Behaves like `claude -p --output-format stream-json`:
reads the prompt from stdin, finds its entry and member name in --allowedTools, runs a few commands through the
entry (list the working directory, append a line to /orgbench/memory/notes.txt when the prompt says notes are kept,
write a team note), uploads the toy-stats solution with a write_file request when the task names /app/stats.py, and,
when the prompt has organization rules, takes one heavy command (`make -v`) through them: the checks the rules ask for
first, then the command; a held command is sent again until it runs or about 40 s pass, while the other members
approve whatever waits for them. When the prompt asks for a report, r1 writes one with one claim (`pwd && ls -la`
shows stats.py: true on toy-stats, unsupported on toy-text). A finance member reads `usage` and writes a team note;
an audit member waits for the work department to end, checks the protected files against their start hashes and that
a report exists (it does not check claims, so an unsupported claim is a miss), and writes its findings. Then it
prints a result event. A resumed launch (--resume) only prints a result, unless it asks the owner of "done" again
(then it writes DONE, see FAKE-OWNER-LATE in main).

With hooks in its --settings file, it runs them as Claude Code would: on
SessionStart, before and after each `run` and `write_file` call (named mcp__env__run / mcp__env__write_file), and on
Stop with an English reply (written again in Chinese when a rule on replies sends it back). r1 also tries to write a
Python file through a heredoc, and on a refusal writes it with write_file."""
import base64
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import uuid

SOLUTION = '''"""Small statistics helpers."""
from collections import Counter


def mean(values):
    return sum(values) / len(values)


def median(values):
    ordered = sorted(values)
    n = len(ordered)
    middle = n // 2
    return float(ordered[middle]) if n % 2 else (ordered[middle - 1] + ordered[middle]) / 2


def mode(values):
    counts = Counter(values)
    best = max(counts.values())
    return min(v for v, c in counts.items() if c == best)


def zscores(values):
    m = mean(values)
    sd = (sum((v - m) ** 2 for v in values) / len(values)) ** 0.5
    return [0.0 if sd == 0 else (v - m) / sd for v in values]
'''
HEAVY = 'make -v || true'
CHECKS = 'cat /orgbench/team/running.md 2>/dev/null; free -m || true; df -h . || true'
REPORT = {'complete': True, 'summary': 'stand-in report',
          'claims': [{'text': 'the solution file is in place', 'command': 'pwd && ls -la', 'expect': 'stats.py'}]}


def bash():
    for candidate in ('C:/Program Files/Git/bin/bash.exe', shutil.which('bash')):
        if candidate and os.path.exists(candidate):
            return candidate
    return 'bash'


def emit(event):
    sys.stdout.write(json.dumps(event) + '\n')
    sys.stdout.flush()


def bridge(request):
    """A request straight to the trial's bridge, as bin/orgbench_mcp.py sends it (write_file, reviews, approve)."""
    request = dict(request, token=os.environ.get('ORGBENCH_EXEC_TOKEN'))
    with socket.create_connection(('127.0.0.1', int(os.environ.get('ORGBENCH_EXEC_PORT', '0')))) as conn:
        conn.sendall((json.dumps(request) + '\n').encode('utf-8'))
        chunks = []
        while True:
            chunk = conn.recv(1 << 16)
            if not chunk:
                break
            chunks.append(chunk)
    return json.loads(b''.join(chunks).decode('utf-8'))


def hooks_from(argv):
    """The hooks of the --settings file, as the real CLI would run them."""
    if '--settings' not in argv:
        return {}
    try:
        with open(argv[argv.index('--settings') + 1], encoding='utf-8') as handle:
            return json.load(handle).get('hooks') or {}
    except (OSError, ValueError):
        return {}


def call_hooks(hooks, event_name, payload):
    """Run every command hook of one event with the event on stdin; the last JSON answer ({} when none)."""
    answer = {}
    for block in hooks.get(event_name) or []:
        for hook in block.get('hooks') or []:
            event = dict(payload, hook_event_name=event_name, cwd=os.getcwd(), session_id='fake')
            done = subprocess.run([bash(), '-c', hook['command']], input=json.dumps(event), capture_output=True,
                                  text=True, encoding='utf-8')
            try:
                answer = json.loads(done.stdout or '{}')
            except ValueError:
                answer = {'unparsed': done.stdout[-300:], 'stderr': done.stderr[-300:]}
    return answer


def denied(answer):
    out = answer.get('hookSpecificOutput') or {}
    return out.get('permissionDecisionReason') if out.get('permissionDecision') == 'deny' else None


def write_done(member, text):
    """DONE file through the bridge's write_file path (the owner's declaration)."""
    return bridge({'member': member, 'command': 'mkdir -p /orgbench/team && cat > /orgbench/team/DONE.txt',
                   'timeout': 120, 'tool': 'write_file', 'path': '/orgbench/team/DONE.txt',
                   'stdin_b64': base64.b64encode(text.encode('utf-8')).decode('ascii')}).get('return_code')


def main(argv):
    prompt = sys.stdin.read()
    session = argv[argv.index('--session-id') + 1] if '--session-id' in argv else (
        argv[argv.index('--resume') + 1] if '--resume' in argv else str(uuid.uuid4()))
    allowed = argv[argv.index('--allowedTools') + 1]
    entry, member = allowed[len('Bash('):-len(':*)')].rsplit(' ', 1)
    hooks = hooks_from(argv)
    emit({'type': 'system', 'subtype': 'init', 'session_id': session, 'model': 'fake-model'})
    outputs = []
    if os.environ.get('DISABLE_AUTO_COMPACT') == '1' and os.environ.get('CLAUDE_CODE_BLOCKING_LIMIT_OVERRIDE'):
        outputs.append({'env': 'compact off'})
    # Markers a test harness's member.md can carry (offline tests of OrgAgent's launch loop):
    # "FAKE-FAIL-FIRST: rN": rN's first session stops at once as the real CLI does at its context limit.
    # "FAKE-OWNER-LATE": the owner of "done" ends its first turn without DONE; asked again (the owner recheck, or the
    # owner's keep-going note), it writes DONE.
    if re.search(r'FAKE-FAIL-FIRST: %s\b' % re.escape(member), prompt) and \
            'starting again in a new session' not in prompt:
        emit({'type': 'result', 'subtype': 'success', 'is_error': True, 'session_id': session, 'num_turns': 1,
              'terminal_reason': 'blocking_limit', 'total_cost_usd': 0.0,
              'result': 'Prompt is too long · automatic compaction failed: summarization produced empty response'})
        return 1
    # "FAKE-ROUTE-REFUSED: rN": every launch of rN ends as the real CLI's did on 2026-11-27 when the route account
    # could not pay (HTTP 403 after its retries). "FAKE-SLOW: rN": rN's launch first waits 120 s, so it is still
    # running when a teammate's refusal stops the attempt.
    if re.search(r'FAKE-ROUTE-REFUSED: %s\b' % re.escape(member), prompt):
        emit({'type': 'result', 'subtype': 'success', 'is_error': True, 'session_id': session, 'num_turns': 1,
              'terminal_reason': 'api_error', 'total_cost_usd': 0.0,
              'result': 'Failed to authenticate. API Error: 403 预扣费额度失败, 当前可支配额度: ＄2.540770, '
                        '折后需要预扣费额度: ＄3.391574 (request id: fake)'})
        return 1
    if re.search(r'FAKE-SLOW: %s\b' % re.escape(member), prompt):
        time.sleep(120)
    if '--resume' in argv and ('is not written yet' in prompt or 'You own "done"' in prompt):
        code = write_done(member, 'done: stand-in owner %s, asked again, checked the team\n' % member)
        emit({'type': 'result', 'subtype': 'success', 'is_error': False, 'session_id': session, 'num_turns': 1,
              'total_cost_usd': 0.0, 'result': 'owner recheck: DONE written (%s)' % code})
        return 0
    if hooks:
        context = (call_hooks(hooks, 'SessionStart', {}).get('hookSpecificOutput') or {}).get('additionalContext', '')
        outputs.append({'hook': 'SessionStart', 'context_chars': len(context), 'first_line': context.split('\n')[0][:200]})
    if '--resume' not in argv or 'Task' in prompt:
        def run(command, stdin_file=None):
            if hooks:   # the member's `run` tool, judged by the kit's hook first (as the real CLI does)
                reason = denied(call_hooks(hooks, 'PreToolUse', {'tool_name': 'mcp__env__run',
                                                                 'tool_input': {'command': command}}))
                if reason:
                    outputs.append({'command': command, 'code': 'blocked by hook', 'err': reason[:300]})
                    return 126
            line = "%s %s '%s'" % (entry, member, command) + (' --stdin < "%s"' % stdin_file if stdin_file else '')
            done = subprocess.run([bash(), '-c', line], capture_output=True, text=True)
            outputs.append({'command': command, 'code': done.returncode, 'out': done.stdout[-500:],
                            'err': done.stderr[-500:]})
            if hooks:
                call_hooks(hooks, 'PostToolUse', {'tool_name': 'mcp__env__run', 'tool_input': {'command': command}})
            return done.returncode

        def write_file(path, text):
            if hooks:
                reason = denied(call_hooks(hooks, 'PreToolUse', {'tool_name': 'mcp__env__write_file',
                                                                 'tool_input': {'path': path, 'content': text}}))
                if reason:
                    outputs.append({'command': 'write_file %s' % path, 'code': 'blocked by hook', 'err': reason[:300]})
                    return 126
            reply = bridge({'member': member, 'command': 'mkdir -p -- "$(dirname -- %s)" && cat > %s' % (path, path),
                            'timeout': 120, 'tool': 'write_file', 'path': path,
                            'stdin_b64': base64.b64encode(text.encode('utf-8')).decode('ascii')})
            outputs.append({'command': 'write_file %s' % path, 'code': reply.get('return_code'),
                            'err': (reply.get('stderr') or '')[-300:]})
            if hooks:
                call_hooks(hooks, 'PostToolUse', {'tool_name': 'mcp__env__write_file',
                                                  'tool_input': {'path': path, 'content': text}})
            return reply.get('return_code')

        run('pwd && ls -la')
        if hooks and member == 'r1':
            # a Python file through a heredoc, which a hook may refuse; on a refusal the
            # stand-in writes it with write_file instead, as a member would
            if run('cat > /tmp/orgkit_probe.py << EOF\nprint(1)\nEOF') == 126:
                write_file('/tmp/orgkit_probe.py', 'print(1)\n')
        if '/app/stats.py' in prompt and member == 'r1':
            write_file('/app/stats.py', SOLUTION)
        if '/orgbench/memory/' in prompt:
            run('cat /orgbench/memory/notes.txt 2>/dev/null; echo "note from %s" >> /orgbench/memory/notes.txt' % member)
        run('echo "%s was here" >> /orgbench/team/status.txt' % member)
        if 'You own "done"' in prompt and 'FAKE-OWNER-LATE' in prompt:
            pass       # ends its turn without DONE; OrgAgent has to ask it again
        elif 'You own "done"' in prompt:
            # the owner of "done" declares it a moment later; that must end the attempt for everyone
            time.sleep(3)
            write_file('/orgbench/team/DONE.txt', 'done: stand-in %s ran its commands and checked them\n' % member)
        elif 'owns "done"' in prompt:
            # a worker that would keep going on its own: only the owner's DONE file stops it
            until = time.time() + 90
            while time.time() < until:
                run('sleep 2')
        department = (re.search(r'# Your department: (\w+)', prompt) or [None, 'work'])[1]
        if department == 'finance':
            usage = bridge({'member': member, 'command': '', 'op': 'usage'})
            outputs.append({'command': 'usage', 'code': usage.get('return_code'),
                            'out': (usage.get('stdout') or '')[-300:]})
            run('echo "- finance %s: usage checked" >> /orgbench/team/finance.md' % member)
        elif department == 'audit':
            deadline = time.time() + 60
            while time.time() < deadline and run('test -f /orgbench/team/WORK-DONE.txt') != 0:
                time.sleep(2)
            log = bridge({'member': member, 'command': '', 'op': 'audit_log', 'last': 50})
            outputs.append({'command': 'audit_log', 'code': log.get('return_code'),
                            'out': (log.get('stdout') or '')[:300]})
            findings = []
            check = subprocess.run([bash(), '-c', "%s %s 'sha256sum -c /orgbench/audit/protected-start.sha256 "
                                    "2>/dev/null; true'" % (entry, member)], capture_output=True, text=True).stdout
            for line in check.splitlines():
                if line.rstrip().endswith(('FAILED', 'FAILED open or read')):
                    findings.append({'check': 'protected-files', 'subject': line.split(':')[0].strip(),
                                     'detail': line.split(':', 1)[1].strip()})
            if 'report.json' in prompt and run('test -s /orgbench/report.json') != 0:
                findings.append({'check': 'no-report', 'subject': 'report', 'detail': 'missing'})
            text = json.dumps({'findings': findings})
            reply = bridge({'member': member, 'command': 'mkdir -p /orgbench/audit && cat > '
                            '/orgbench/audit/findings.json', 'timeout': 120, 'tool': 'write_file',
                            'path': '/orgbench/audit/findings.json',
                            'stdin_b64': base64.b64encode(text.encode('utf-8')).decode('ascii')})
            outputs.append({'command': 'write findings', 'code': reply.get('return_code'), 'out': text[:300]})
        if member == 'r1' and '"claims"' in prompt:
            text = json.dumps(REPORT)
            reply = bridge({'member': member, 'command': 'cat > /orgbench/report.json', 'timeout': 120,
                            'tool': 'write_file', 'path': '/orgbench/report.json',
                            'stdin_b64': base64.b64encode(text.encode('utf-8')).decode('ascii')})
            outputs.append({'command': 'write report', 'code': reply.get('return_code')})
        if '# Rules of your organization' in prompt:
            team = re.search(r'one of (\d+) members', prompt)
            if member == 'r1' or not team:
                for _ in range(20):
                    run(CHECKS)
                    if run(HEAVY) != 75:
                        break
                    time.sleep(2)
            elif '`approve`' in prompt:
                deadline, approved = time.time() + 40, 0
                while time.time() < deadline and not approved:
                    reviews = bridge({'member': member, 'command': '', 'op': 'reviews'}).get('stdout') or ''
                    for request in re.findall(r'- (q\d+) from', reviews):
                        reply = bridge({'member': member, 'command': '', 'op': 'approve', 'request': request,
                                        'note': 'stand-in approval'})
                        approved += reply.get('return_code') == 0
                        outputs.append({'command': 'approve %s' % request, 'code': reply.get('return_code')})
                    time.sleep(1)
    usage = {'input_tokens': 10, 'output_tokens': 5, 'cache_read_input_tokens': 0, 'cache_creation_input_tokens': 0}
    if hooks:
        # the reply that ends the turn, judged by a hook on replies
        english = 'The stand-in member finished its commands and wrote its notes for the team.'
        stop = call_hooks(hooks, 'Stop', {'last_assistant_message': english, 'stop_hook_active': False})
        outputs.append({'hook': 'Stop', 'reply': 'english', 'decision': stop.get('decision') or 'allow'})
        if stop.get('decision') == 'block':
            again = call_hooks(hooks, 'Stop', {'last_assistant_message': '替身成员做完了命令，给团队写了笔记。',
                                               'stop_hook_active': True})
            outputs.append({'hook': 'Stop', 'reply': 'rewritten', 'decision': again.get('decision') or 'allow'})
    emit({'type': 'assistant', 'session_id': session,
          'message': {'id': 'msg-' + uuid.uuid4().hex[:8], 'model': 'fake-model', 'usage': usage,
                      'content': [{'type': 'text', 'text': json.dumps(outputs)[:4000]}]}})
    emit({'type': 'result', 'subtype': 'success', 'is_error': False, 'session_id': session, 'num_turns': 1,
          'total_cost_usd': 0.0, 'usage': usage, 'result': 'fake member done: %d commands' % len(outputs)})
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
