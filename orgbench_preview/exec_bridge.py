"""In-process bridge from host-side member CLIs to Harbor's environment.exec.

The agent starts one bridge per trial on 127.0.0.1 (a free port) with a random secret. Members reach it only through
bin/orgbench-exec and bin/orgbench_mcp.py, so their commands run inside the trial's environment (any Harbor environment
type), never on the host, and the container needs no network. Every command is appended to <log> (member, command,
exit code, seconds, output sizes, whether it hit its time limit or its client hung up). Commands run with `bash -c` in
the task's working directory as the environment's default user.

Nothing a command starts keeps running unnoticed. Harbor's own exec timeout only ends the host's client (for Docker,
`docker compose exec`); the process in the container runs on. So every command carries a mark, ORGBENCH_RUN=<id>, in
its environment, and runs under coreutils `timeout`, which at the time limit signals the command's whole process group
(TERM, then KILL after KILL_GRACE s); the member still gets the output printed so far. When the limit passes, when
Harbor's exec gives up, or when the client hangs up first (its tool's own time limit, or the member was stopped), the
bridge also signals every process in the environment whose environment holds that mark, including ones that left the
group (setsid). At the end of the trial, close() does the same for every mark, so no member command runs on into the
state copy or the verifier. The log records how many processes each stop signalled.

With an outputs log (the audit's record), every command a member sends, run or refused, is also appended there with
its output (the first OUTPUT_HEAD and the last OUTPUT_TAIL characters of stdout and of stderr). Requests that are not
commands: `reviews` / `approve` / `reject` (the rule engine's approvals), `usage` (the finance meter's figures, for
every member when the trial has a meter) and `audit_log` (the outputs log, for audit department members only).
"""
from __future__ import annotations

import asyncio
import base64
import json
import re
import secrets
import shlex
import tempfile
import time
import uuid
from pathlib import Path

from orgbench_preview import rules as rules_mod

MAX_LINE = 128 * 1024 * 1024    # one request line, base64 stdin included
MAX_OUTPUT = 200_000             # characters of stdout and of stderr returned per command
KILL_GRACE = 10                  # seconds between TERM and KILL when a command passes its time limit
EXEC_MARGIN = 30                 # Harbor's own exec limit comes this long after the command's; only a hung exec meets it
MARK = 'ORGBENCH_RUN'
TIMED_OUT = 124
STOPPED_NOTE = 'orgbench-exec: command stopped after %d s (its time limit; pass a longer timeout to let it finish)\n'
OUTPUT_HEAD = 4_000              # outputs log: characters kept from the start and from the end of stdout / stderr
OUTPUT_TAIL = 16_000
AUDIT_LOG_LAST = 20              # audit_log: entries shown by default (at most AUDIT_LOG_MAX)
AUDIT_LOG_MAX = 100


def clip(text: str | None) -> str:
    text = text or ''
    if len(text) <= MAX_OUTPUT:
        return text
    return text[:MAX_OUTPUT] + '\n[orgbench-exec: output cut at %d of %d characters]\n' % (MAX_OUTPUT, len(text))


def keep_ends(text: str | None, head: int = OUTPUT_HEAD, tail: int = OUTPUT_TAIL) -> str:
    text = text or ''
    if len(text) <= head + tail:
        return text
    return text[:head] + '\n[... %d characters left out ...]\n' % (len(text) - head - tail) + text[-tail:]


def short(text: str, limit: int) -> str:
    text = ' '.join(str(text or '').split())
    return text if len(text) <= limit else text[:limit - 3] + '...'


def last_lines(text: str, limit: int) -> str:
    text = (text or '').rstrip()
    return text if len(text) <= limit else '...' + text[-limit:]


def stop_script(pattern: str) -> str:
    """Bash that TERMs every process whose environment has an entry matching the glob `pattern` (ORGBENCH_RUN=<id>, or
    ORGBENCH_RUN=* for all) and, if there were any, KILLs what is left two seconds later; prints "orgbench-stop: N".
    It must run as the user member commands run as: reading another user's /proc/<pid>/environ needs CAP_SYS_PTRACE,
    which Docker does not give even to root (a root stop found nothing in the 2026-11-18 container check). Builtins
    only, apart from sleep."""
    return ('s() { n=0; for p in /proc/[0-9]*; do while IFS= read -r -d "" v; do case "$v" in %s) '
            'kill -$1 "${p#/proc/}" 2>/dev/null && n=$((n+1)); break;; esac; done 2>/dev/null < "$p/environ"; '
            'done; }; s TERM; t=$n; if [ $t -gt 0 ]; then sleep 2; s KILL; fi; echo "orgbench-stop: $t"' % pattern)


def command_script(workdir: str, command: str, timeout: int, run_id: str, stdin_path: str | None = None,
                   member: str | None = None) -> str:
    """What Harbor's `bash -c` runs for one member command (the command text appears once, in $c)."""
    # the command runs in a subshell of `bash -c`; a newline before ')' keeps heredocs and comments intact
    inner = 'cd %s && ( %s\n)' % (shlex.quote(workdir), command)
    if stdin_path:
        inner += ' < %s' % stdin_path
    who = 'export ORGBENCH_MEMBER=%s; ' % shlex.quote(member) if member else ''
    # coreutils timeout puts the command in a process group of its own and signals the whole group at the limit; an
    # image without a working `timeout -k` falls back to Harbor's limit, after which the bridge stops the mark
    return ('export %s=%s; %sc=%s; if timeout -k 1 5 true >/dev/null 2>&1; then exec timeout -k %d %d bash -c "$c"; '
            'else exec bash -c "$c"; fi' % (MARK, run_id, who, shlex.quote(inner), KILL_GRACE, timeout))


class ExecBridge:
    def __init__(self, environment, members, workdir: str, log_path: Path, default_timeout: int = 600,
                 max_timeout: int = 1800, deadline: float | None = None, engine=None, departments: dict | None = None,
                 meter=None, outputs_path: Path | None = None):
        self.environment = environment
        self.engine = engine          # orgbench_preview.rules.RuleEngine, or None: no enforced rules
        self.members = set(members)
        self.departments = {m: (departments or {}).get(m, 'work') for m in members}
        self.meter = meter            # orgbench_preview.finance.Meter, or None
        self.outputs_path = Path(outputs_path) if outputs_path else None
        self.outputs: list[dict] = []  # the outputs log in memory (what audit_log shows)
        self.workdir = workdir
        self.log_path = Path(log_path)
        self.default_timeout = default_timeout
        self.max_timeout = max_timeout
        self.deadline = deadline
        self.token = secrets.token_hex(16)
        self.server = None
        self.port = None
        self.count = 0
        self.closed = False
        self.stopped_at_end = None  # processes close() signalled

    async def start(self) -> 'ExecBridge':
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.server = await asyncio.start_server(self._handle, '127.0.0.1', 0, limit=MAX_LINE)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def close(self) -> None:
        """End of the trial: refuse new commands and stop every command still running, with what it started."""
        self.closed = True
        self.stopped_at_end = await self._stop('*')
        if self.server is not None:
            self.server.close()
            try:
                await asyncio.wait_for(self.server.wait_closed(), timeout=5)
            except (asyncio.TimeoutError, Exception):
                pass

    def env(self) -> dict:
        return {'ORGBENCH_EXEC_PORT': str(self.port), 'ORGBENCH_EXEC_TOKEN': self.token}

    def _timeout(self, requested) -> int:
        try:
            value = int(requested) if requested else self.default_timeout
        except (TypeError, ValueError):
            value = self.default_timeout
        value = max(1, min(value, self.max_timeout))
        if self.deadline is not None:  # never past the trial's own end
            value = max(1, min(value, int(self.deadline - time.time())))
        return value

    async def _stop(self, run_id: str) -> int | None:
        """Signal every process in the environment that carries the mark of run `run_id` ('*': of any run). Runs as the
        environment's default user, like member commands (see stop_script). Returns how many it signalled."""
        try:
            result = await self.environment.exec(stop_script('%s=%s' % (MARK, run_id)), timeout_sec=60)
            match = re.search(r'orgbench-stop: (\d+)', result.stdout or '')
            return int(match.group(1)) if match else None
        except Exception:
            return None

    @staticmethod
    async def _hangup(reader) -> None:
        """Returns once the client has closed its connection. Clients send one request line and keep the connection
        open until the reply (bin/orgbench_exec_client.py, bin/orgbench_mcp.py), so end of input means they are gone."""
        try:
            while await reader.read(1 << 16):
                pass
        except Exception:
            pass

    def _op(self, request: dict) -> dict:
        """Requests that are not commands: the approval tools (reviews, approve, reject), usage and audit_log."""
        member, op = request.get('member'), request.get('op')
        if op == 'usage':
            if self.meter is None:
                return {'stdout': 'This task has no budget and no usage meter.\n', 'stderr': '', 'return_code': 0}
            return {'stdout': self.meter.text(), 'stderr': '', 'return_code': 0}
        if op == 'audit_log':
            if self.departments.get(member) != 'audit' or self.outputs_path is None:
                return {'stdout': '', 'stderr': 'orgbench-exec: audit_log is for the audit department\n',
                        'return_code': 126}
            return {'stdout': self.audit_log(request), 'stderr': '', 'return_code': 0}
        if self.engine is None:
            return {'stdout': 'There are no enforced rules in this trial, so there is nothing to review.\n',
                    'stderr': '', 'return_code': 0}
        if op == 'reviews':
            return {'stdout': self.engine.reviews(member), 'stderr': '', 'return_code': 0}
        if op in ('approve', 'reject'):
            ok, text = self.engine.decide(member, request.get('request'), op == 'approve',
                                          request.get('note') or request.get('reason') or '')
            return {'stdout': text if ok else '', 'stderr': '' if ok else text, 'return_code': 0 if ok else 1}
        return {'stdout': '', 'stderr': 'orgbench-exec: unknown request %r\n' % op, 'return_code': 2}

    async def _handle(self, reader, writer) -> None:
        started = time.time()
        request, reply, run_id, gone, stopped = {}, {}, None, False, None
        decision = None
        try:
            line = await reader.readline()
            request = json.loads(line.decode('utf-8'))
            tool = 'write_file' if request.get('tool') == 'write_file' else 'run'
            if request.get('token') != self.token:
                reply = {'stdout': '', 'stderr': 'orgbench-exec: refused (wrong trial secret)\n', 'return_code': 126}
            elif request.get('member') not in self.members:
                reply = {'stdout': '', 'stderr': 'orgbench-exec: refused: %r is not a member of this trial (%s)\n'
                         % (request.get('member'), ', '.join(sorted(self.members))), 'return_code': 126}
            elif self.closed:
                reply = {'stdout': '', 'stderr': 'orgbench-exec: the trial has ended\n', 'return_code': 125}
            elif request.get('op'):
                reply = self._op(request)
            elif self.engine is not None and not (decision := self.engine.check(
                    request['member'], tool, str(request.get('command') or ''), request.get('path'))).runs:
                code = rules_mod.DENIED_CODE if decision.action == 'deny' else rules_mod.HELD_CODE
                reply = {'stdout': '', 'stderr': decision.message, 'return_code': code}
            else:
                run_id = uuid.uuid4().hex[:16]
                run = asyncio.ensure_future(self._run(request, run_id))
                hangup = asyncio.ensure_future(self._hangup(reader))
                try:
                    await asyncio.wait({run, hangup}, return_when=asyncio.FIRST_COMPLETED)
                    if not run.done():
                        # nobody waits for the result any more: stop the command now, not at its time limit
                        gone = True
                        stopped = await self._stop(run_id)
                        await asyncio.wait({run}, timeout=KILL_GRACE + EXEC_MARGIN)
                        if not run.done():
                            run.cancel()
                            await asyncio.wait({run}, timeout=30)
                finally:
                    hangup.cancel()
                if run.done() and not run.cancelled():
                    reply = run.result()  # the run's own error, if any, is reported below as a bridge error
                else:
                    reply = {'stdout': '', 'stderr': 'orgbench-exec: the client hung up; the command was stopped\n',
                             'return_code': TIMED_OUT}
                if self.engine is not None:
                    self.engine.record(request['member'], tool, str(request.get('command') or ''),
                                       request.get('path'))
        except Exception as error:  # a bad request or a failed exec is the member's error, not the agent's
            reply = {'stdout': '', 'stderr': 'orgbench-exec: bridge error: %s\n' % error, 'return_code': 125}
        timed_out = bool(reply.pop('_timed_out', False))
        if '_stopped' in reply:
            stopped = reply.pop('_stopped')
        try:
            if not gone:
                writer.write((json.dumps(reply) + '\n').encode('utf-8'))
                await writer.drain()
            writer.close()
        except Exception:
            pass
        self.count += 1
        entry = {'at': round(started, 3), 'seconds': round(time.time() - started, 3),
                 'member': request.get('member'), 'command': str(request.get('command') or '')[:4000],
                 'stdin_bytes': len(base64.b64decode(request['stdin_b64'])) if request.get('stdin_b64') else 0,
                 'return_code': reply.get('return_code'), 'stdout_chars': len(reply.get('stdout') or ''),
                 'stderr_chars': len(reply.get('stderr') or ''), 'run': run_id, 'timed_out': timed_out,
                 'client_gone': gone, 'stopped': stopped, 'tool': request.get('tool') or 'run'}
        if request.get('member') in self.departments and len(set(self.departments.values())) > 1:
            entry['department'] = self.departments[request.get('member')]
        if request.get('op'):
            entry.update(op=request.get('op'), request=request.get('request'))
        if decision is not None and decision.rule is not None:
            entry.update(rule=decision.rule['id'], rule_action=decision.action, request=decision.request)
        with self.log_path.open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + '\n')
        if self.outputs_path is not None and not request.get('op') and request.get('member') in self.members \
                and request.get('token') == self.token:
            self._record_output(entry, request, reply, ran=run_id is not None)

    def _record_output(self, entry: dict, request: dict, reply: dict, ran: bool) -> None:
        record = {'i': len(self.outputs) + 1, 'at': entry['at'], 'seconds': entry['seconds'],
                  'member': entry['member'], 'department': self.departments.get(entry['member'], 'work'),
                  'tool': entry['tool'], 'path': request.get('path'), 'command': str(request.get('command') or ''),
                  'ran': ran, 'return_code': entry['return_code'], 'timed_out': entry['timed_out'],
                  'rule': entry.get('rule'), 'rule_action': entry.get('rule_action'),
                  'stdout': keep_ends(reply.get('stdout')), 'stderr': keep_ends(reply.get('stderr'))}
        self.outputs.append(record)
        with self.outputs_path.open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + '\n')

    def audit_log(self, request: dict) -> str:
        """The outputs log as the audit_log tool shows it: the last `last` entries (default AUDIT_LOG_LAST) that match
        the filters `member` and `contains`, newest last, each with the end of its output; or one entry in full."""
        if request.get('entry'):
            try:
                number = int(request['entry'])
                record = self.outputs[number - 1]
                assert number >= 1
            except (ValueError, TypeError, IndexError, AssertionError):
                return 'No entry %r (entries 1 to %d).\n' % (request.get('entry'), len(self.outputs))
            return ('#%d %s %s (%s) %s%s, exit %s, %.1f s\n%s: %s\n--- stdout ---\n%s\n--- stderr ---\n%s\n' % (
                record['i'], time.strftime('%H:%M:%S', time.gmtime(record['at'])), record['member'],
                record['department'], record['tool'], ' ' + record['path'] if record.get('path') else '',
                record['return_code'], record['seconds'], 'command' if record['ran'] else 'NOT RUN',
                record['command'][:4000], record['stdout'], record['stderr']))
        member, contains = request.get('filter_member'), str(request.get('contains') or '')
        try:
            last = max(1, min(int(request.get('last') or AUDIT_LOG_LAST), AUDIT_LOG_MAX))
        except (TypeError, ValueError):
            last = AUDIT_LOG_LAST
        chosen = [r for r in self.outputs if (not member or r['member'] == member)
                  and (not contains or contains in r['command'] or contains in r['stdout'] or contains in r['stderr']
                       or contains in (r.get('path') or ''))]
        lines = ['%d commands so far; %d match%s; showing the last %d (newest last). `audit_log` with entry=N shows '
                 'one in full.' % (len(self.outputs), len(chosen), ' (member=%s, contains=%r)' % (member, contains)
                                   if member or contains else '', min(last, len(chosen)))]
        for record in chosen[-last:]:
            rule = ''
            if record.get('rule'):
                rule = ' [rule %s: %s]' % (record['rule'], record.get('rule_action'))
            lines.append('#%d %s %s (%s) %s exit %s%s%s: %s' % (
                record['i'], time.strftime('%H:%M:%S', time.gmtime(record['at'])), record['member'],
                record['department'], record['tool'], record['return_code'], '' if record['ran'] else ' NOT RUN',
                rule, short(record['path'] if record['tool'] == 'write_file' and record.get('path')
                            else record['command'], 300)))
            tail = last_lines(record['stdout'] + ('\n' + record['stderr'] if record['stderr'] else ''), 400)
            if tail:
                lines.append('    | ' + tail.replace('\n', '\n    | '))
        return '\n'.join(lines) + '\n'

    async def _run(self, request: dict, run_id: str) -> dict:
        command = str(request.get('command') or '')
        timeout = self._timeout(request.get('timeout'))
        stdin_path = None
        if request.get('stdin_b64') is not None:
            stdin_path = '/tmp/orgbench-stdin-%s' % uuid.uuid4().hex
            with tempfile.TemporaryDirectory() as tmp:
                local = Path(tmp) / 'stdin'
                local.write_bytes(base64.b64decode(request['stdin_b64']))
                await self.environment.upload_file(local, stdin_path)
            await self.environment.exec('chmod a+r %s' % stdin_path, user='root', timeout_sec=60)
        script = command_script(self.workdir, command, timeout, run_id, stdin_path, request.get('member'))
        started = time.time()
        try:
            result = await asyncio.wait_for(self.environment.exec(script, timeout_sec=timeout + EXEC_MARGIN),
                                            timeout=timeout + EXEC_MARGIN + 30)
            reply = {'stdout': clip(result.stdout), 'stderr': clip(result.stderr), 'return_code': result.return_code}
            # `timeout` exits 124 at the limit; a command that exits 124 by itself does so before the limit
            if result.return_code == TIMED_OUT and time.time() - started >= timeout:
                reply['stderr'] += STOPPED_NOTE % timeout
                reply['_timed_out'] = True
        except asyncio.TimeoutError:
            reply = {'stdout': '', 'stderr': STOPPED_NOTE % timeout, 'return_code': TIMED_OUT, '_timed_out': True}
        except Exception as error:
            # Harbor's environments raise their own timeout error ("Command timed out after N seconds"); report it as
            # a timeout (124), not as a broken bridge (125), so the member knows to pass a longer timeout
            if 'timed out' not in str(error).lower():
                await self._stop(run_id)
                raise
            reply = {'stdout': '', 'stderr': STOPPED_NOTE % timeout, 'return_code': TIMED_OUT, '_timed_out': True}
        finally:
            if stdin_path:
                try:
                    await self.environment.exec('rm -f %s' % stdin_path, user='root', timeout_sec=60)
                except Exception:
                    pass
        if reply.get('_timed_out'):
            # what left the command's process group (setsid, daemons) is still marked
            reply['_stopped'] = await self._stop(run_id)
        return reply
