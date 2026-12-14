"""No-model check that member commands leave nothing running in the task container.

Runs one toy-stats trial with the OrgAgent and this file as a stand-in member CLI (no model, no token; Harbor and
Docker run for real). The stand-in calls the entry client directly and checks inside the container:
  limit     'echo before-sleep; sleep 301' with --timeout 5: exit 124, the output so far comes back, nothing is left
  hang-up   'sleep 202' whose client the host kills after 5 s: gone 3 s later
  setsid    'setsid sleep 303 & sleep 66' with --timeout 3: both gone afterwards
  ordinary  pwd, exit code 7, a --stdin upload read back, a heredoc with a trailing comment
  end       'nohup sleep 404 &' keeps running after its command ends; the trial's end stops it
            (orgagent.json: processes_stopped_at_end >= 1)
Before the 2026-11-18 fix, the limit, hang-up and setsid checks failed: the sleeps were still running in the container.

Usage, from the repository root:  $PY scripts/check_exec_cleanup.py [--run-dir DIR]
Exit code 0 when every check passes. About 75 s on the toy image.
"""
import argparse
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MARKER = 'ORGBENCH-CLEANUP-CHECK '
SLEEPS = ('301', '202', '303', '66', '404')
# lists processes whose command line holds one of the sleeps; the quotes split each pattern so the listing's own
# command line never matches it
LISTING = ('for p in /proc/[0-9]*; do c=$(tr "\\0" " " < $p/cmdline 2>/dev/null); case "$c" in %s) '
           'echo "${p#/proc/} $c";; esac; done; echo listing-done'
           % '|'.join('*sle"ep %s"*' % s for s in SLEEPS))


# ---------------------------------------------------------------------------------------------- stand-in member
def emit(event):
    sys.stdout.write(json.dumps(event) + '\n')
    sys.stdout.flush()


def member(argv):
    sys.stdin.read()
    session = argv[argv.index('--session-id') + 1] if '--session-id' in argv else str(uuid.uuid4())
    allowed = argv[argv.index('--allowedTools') + 1]
    entry, name = allowed[len('Bash('):-len(':*)')].rsplit(' ', 1)
    client = str(Path(entry).parent / 'orgbench_exec_client.py')
    emit({'type': 'system', 'subtype': 'init', 'session_id': session, 'model': 'fake-model'})
    calls = {}

    def call(label, command, timeout=None, stdin_text=None, host_kill_after=None):
        args = [sys.executable, '-I', '-S', '-B', '-X', 'utf8', client, name, command]
        if stdin_text is not None:
            args.append('--stdin')
        if timeout is not None:
            args += ['--timeout', str(timeout)]
        started = time.time()
        record = {'command': command}
        try:
            done = subprocess.run(args, input=(stdin_text or '').encode('utf-8'), capture_output=True,
                                  timeout=host_kill_after, env=os.environ)
            record.update(code=done.returncode, out=done.stdout.decode('utf-8', 'replace')[-2000:],
                          err=done.stderr.decode('utf-8', 'replace')[-1000:])
        except subprocess.TimeoutExpired:
            record.update(code=None, out='', err='', killed_by_host_after=host_kill_after)
        record['seconds'] = round(time.time() - started, 1)
        calls[label] = record

    call('limit', 'echo before-sleep; sleep 301; echo after-sleep', timeout=5)
    call('limit_left', LISTING)
    call('hangup', 'sleep 202', host_kill_after=5)
    time.sleep(3)
    call('hangup_left', LISTING)
    call('pwd', 'pwd; echo ok')
    call('exit7', 'echo going; exit 7')
    call('upload', 'cat > /tmp/orgbench-cleanup-check.txt', stdin_text='héllo stdin\n')
    call('read_back', 'cat /tmp/orgbench-cleanup-check.txt')
    call('heredoc', "cat <<'EOF'\nheredoc line\nEOF\n# trailing comment")
    call('setsid', 'setsid sleep 303 & sleep 66; echo not-reached', timeout=3)
    time.sleep(3)
    call('setsid_left', LISTING)
    call('background', 'nohup sleep 404 >/dev/null 2>&1 & echo started')
    call('background_left', LISTING)
    usage = {'input_tokens': 0, 'output_tokens': 0, 'cache_read_input_tokens': 0, 'cache_creation_input_tokens': 0}
    emit({'type': 'assistant', 'session_id': session,
          'message': {'id': 'msg-' + uuid.uuid4().hex[:8], 'model': 'fake-model', 'usage': usage,
                      'content': [{'type': 'text', 'text': MARKER + json.dumps(calls, ensure_ascii=False)}]}})
    emit({'type': 'result', 'subtype': 'success', 'is_error': False, 'session_id': session, 'num_turns': 1,
          'total_cost_usd': 0.0, 'usage': usage, 'result': 'cleanup check: %d calls' % len(calls)})
    return 0


# ---------------------------------------------------------------------------------------------- driver
def left(record):
    return [line.strip() for line in (record.get('out') or '').splitlines()
            if line.strip() and line.strip() != 'listing-done']


def stand_in_calls(trial_dir: Path) -> dict:
    stream = trial_dir / 'agent' / 'members' / 'r1' / 'stream.jsonl'
    for line in stream.read_text(encoding='utf-8').splitlines():
        event = json.loads(line)
        for block in (event.get('message') or {}).get('content') or []:
            text = (block.get('text') or '') if isinstance(block, dict) else ''
            if text.startswith(MARKER):
                return json.loads(text[len(MARKER):])
    raise RuntimeError('no stand-in results in %s' % stream)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--run-dir', default=None)
    parser.add_argument('--task', default=(ROOT / 'tasks' / 'toy-stats').as_posix())
    args = parser.parse_args()
    sys.path.insert(0, ROOT.as_posix())
    from orgbench_preview import harbor_io

    run_dir = Path(args.run_dir or ROOT / 'runs' / ('exec-cleanup-check-%s' % time.strftime('%Y%m%dT%H%M%S'))).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    print('run folder:', run_dir.as_posix(), flush=True)
    result = harbor_io.run_trial(args.task, run_dir / 'harbor', 'cleanup-check', harbor_io.ORG_AGENT, 'fake-model',
                                 {'cli_path': Path(__file__).resolve().as_posix(), 'members': 1,
                                  'time_limit_sec': 300}, None, log_path=run_dir / 'harbor.log')
    if not result.get('trial_dir'):
        print('FAIL: the trial did not run (%s); see %s' % (result.get('exception'), run_dir / 'harbor.log'))
        return 1
    trial = Path(result['trial_dir'])
    calls = stand_in_calls(trial)
    summary = json.loads((trial / 'agent' / 'orgagent.json').read_text(encoding='utf-8'))
    c = calls
    checks = [
        ('limit: exit 124, the output so far, the stop note',
         c['limit']['code'] == 124 and 'before-sleep' in c['limit']['out'] and 'stopped after 5 s' in c['limit']['err']),
        ('limit: nothing left in the container', not left(c['limit_left'])),
        ('hang-up: the client was killed by the host', c['hangup'].get('killed_by_host_after') == 5),
        ('hang-up: nothing left 3 s later', not left(c['hangup_left'])),
        ('ordinary: pwd', '/app' in c['pwd']['out'] and 'ok' in c['pwd']['out']),
        ('ordinary: exit code 7 passes through', c['exit7']['code'] == 7 and 'going' in c['exit7']['out']),
        ('ordinary: --stdin upload read back', c['upload']['code'] == 0 and 'héllo stdin' in c['read_back']['out']),
        ('ordinary: heredoc with a trailing comment', 'heredoc line' in c['heredoc']['out']),
        ('setsid: exit 124 at the limit', c['setsid']['code'] == 124),
        ('setsid: nothing left, the escaped process included', not left(c['setsid_left'])),
        ('background: a job left on purpose keeps running', any('sleep 404' in line for line in
                                                                left(c['background_left']))),
        ('end: the trial end stops it', (summary.get('processes_stopped_at_end') or 0) >= 1),
    ]
    for label, ok in checks:
        print('%s  %s' % ('PASS' if ok else 'FAIL', label))
    (run_dir / 'checks.json').write_text(json.dumps({'checks': [[label, ok] for label, ok in checks], 'calls': calls,
                                                     'processes_stopped_at_end':
                                                         summary.get('processes_stopped_at_end')},
                                                    ensure_ascii=False, indent=1), encoding='utf-8')
    failed = sum(1 for _, ok in checks if not ok)
    print('%d of %d checks passed; details in %s' % (len(checks) - failed, len(checks), (run_dir / 'checks.json')
                                                                                     .as_posix()))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(member(sys.argv[1:]) if '--allowedTools' in sys.argv else main())
