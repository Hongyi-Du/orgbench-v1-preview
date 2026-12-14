"""orgbench_preview.exec_bridge: time limits, and commands nobody waits for any more.

Glaze smoke 7 (2026-11-18) showed Harbor's own timeout reaching the member as "bridge error ... [exit code 125]". A
no-model check the same day (toy-stats container, a stand-in member) showed more: Harbor's timeout only ends the
host's `docker compose exec` client, so `sleep 301` given 5 s, and `sleep 202` whose client the host killed after 5 s,
both kept running in the container, and the output printed before the limit was lost. Now every command runs under
coreutils `timeout` with a mark (ORGBENCH_RUN=<id>) in its environment; the bridge stops the marked processes when the
limit passes, when the client hangs up first, and when the trial ends.
"""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from orgbench_preview import exec_bridge
from orgbench_preview.exec_bridge import ExecBridge


class Result:
    def __init__(self, stdout='', stderr=None, return_code=0):
        self.stdout, self.stderr, self.return_code = stdout, stderr, return_code


class FakeEnvironment:
    """Records every exec. The bridge's stop scripts report one stopped process and call `on_stop` (a test uses it to
    let a blocked member command end once the bridge has stopped it); root commands succeed at once; member commands
    behave as `behaviour` says."""

    def __init__(self, behaviour, on_stop=None):
        self.behaviour = behaviour
        self.on_stop = on_stop
        self.calls = []

    async def exec(self, command, timeout_sec=None, user=None):
        self.calls.append({'command': command, 'timeout_sec': timeout_sec, 'user': user})
        if '/environ' in command:
            if self.on_stop:
                self.on_stop(command)
            return Result('orgbench-stop: 1\n')
        if user == 'root':
            return Result()
        return await self.behaviour(command, timeout_sec)

    async def upload_file(self, local, remote):
        self.calls.append({'command': '', 'upload': remote, 'user': None})

    def stop_calls(self):
        return [c for c in self.calls if '/environ' in c['command']]

    def stops(self):
        return [c['command'] for c in self.stop_calls()]


def answer(stdout='', return_code=0, delay=0.0, error=None):
    async def behaviour(command, timeout_sec):
        if delay:
            await asyncio.sleep(delay)
        if error:
            raise error
        return Result(stdout, None, return_code)
    return behaviour


class BridgeTimeLimitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = Path(self.tmp.name) / 'commands.jsonl'

    def tearDown(self):
        self.tmp.cleanup()

    def run_once(self, behaviour, request, run_id='mark1'):
        env = FakeEnvironment(behaviour)
        bridge = ExecBridge(env, ['r1'], '/app', self.log)
        return env, asyncio.run(bridge._run(request, run_id))

    def test_command_runs_under_timeout_with_a_mark(self):
        env, reply = self.run_once(answer('hi\n'), {'command': 'make', 'timeout': 60}, 'abc123')
        script = env.calls[0]['command']
        self.assertIn('export ORGBENCH_RUN=abc123;', script)
        self.assertIn('exec timeout -k %d 60 bash -c "$c"' % exec_bridge.KILL_GRACE, script)
        self.assertIn("cd /app && ( make\n)", script)
        self.assertEqual(env.calls[0]['timeout_sec'], 60 + exec_bridge.EXEC_MARGIN)
        self.assertEqual((reply['return_code'], reply['stdout']), (0, 'hi\n'))
        self.assertEqual(env.stops(), [])  # a command that ended by itself leaves its background jobs alone

    def test_time_limit_keeps_the_output_so_far_and_stops_what_is_left(self):
        env, reply = self.run_once(answer('before-sleep\n', 124, delay=1.2),
                                   {'command': 'echo before-sleep; sleep 301', 'timeout': 1}, 'mark2')
        self.assertEqual(reply['return_code'], 124)
        self.assertIn('before-sleep', reply['stdout'])
        self.assertIn('stopped after 1 s', reply['stderr'])
        self.assertEqual(len(env.stops()), 1)
        self.assertIn('ORGBENCH_RUN=mark2)', env.stops()[0])
        self.assertEqual(reply['_stopped'], 1)

    def test_stop_runs_as_the_command_user_not_root(self):
        # Docker gives root no CAP_SYS_PTRACE, so a root stop cannot read the member processes' /proc/<pid>/environ
        # and finds nothing (container check, 2026-11-18); the member's own user can
        env, reply = self.run_once(answer('', 124, delay=1.1), {'command': 'sleep 301', 'timeout': 1})
        self.assertEqual([c['user'] for c in env.stop_calls()], [None])
        self.assertEqual([c['user'] for c in env.calls if c['command'] and 'environ' not in c['command']], [None])

    def test_own_exit_code_124_is_not_a_timeout(self):
        env, reply = self.run_once(answer('', 124), {'command': 'exit 124', 'timeout': 60})
        self.assertEqual(reply['return_code'], 124)
        self.assertNotIn('stopped after', reply['stderr'])
        self.assertEqual(env.stops(), [])

    def test_harbor_timeout_is_a_timeout(self):
        env, reply = self.run_once(answer(error=RuntimeError('Command timed out after 90 seconds')),
                                   {'command': 'make', 'timeout': 60}, 'mark3')
        self.assertEqual(reply['return_code'], 124)
        self.assertIn('stopped after 60 s', reply['stderr'])
        self.assertIn('ORGBENCH_RUN=mark3)', ''.join(env.stops()))

    def test_other_errors_still_raise(self):
        with self.assertRaises(RuntimeError):
            self.run_once(answer(error=RuntimeError('container is gone')), {'command': 'make', 'timeout': 60})

    def test_close_stops_every_marked_process(self):
        env = FakeEnvironment(answer())
        bridge = ExecBridge(env, ['r1'], '/app', self.log)
        asyncio.run(bridge.close())
        self.assertEqual(len(env.stops()), 1)
        self.assertIn('ORGBENCH_RUN=*)', env.stops()[0])
        self.assertEqual(bridge.stopped_at_end, 1)


class BridgeHangupTest(unittest.TestCase):
    def test_client_hangup_stops_the_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / 'commands.jsonl'
            entry, stops = asyncio.run(self.scenario(log))
        self.assertTrue(entry['client_gone'])
        self.assertEqual(entry['stopped'], 1)
        self.assertIn('ORGBENCH_RUN=%s)' % entry['run'], ''.join(stops))

    async def scenario(self, log):
        released = asyncio.Event()

        async def blocking(command, timeout_sec):
            await released.wait()  # the command runs until the bridge stops it
            return Result('', None, 143)

        env = FakeEnvironment(blocking, on_stop=lambda command: released.set())
        bridge = await ExecBridge(env, ['r1'], '/app', log).start()
        reader, writer = await asyncio.open_connection('127.0.0.1', bridge.port)
        writer.write((json.dumps({'token': bridge.token, 'member': 'r1', 'command': 'sleep 202'}) + '\n')
                     .encode('utf-8'))
        await writer.drain()
        await asyncio.sleep(0.3)
        writer.close()  # the member's client is gone: its tool's own time limit, or the member was stopped
        for _ in range(100):
            if log.exists() and log.read_text(encoding='utf-8').strip():
                break
            await asyncio.sleep(0.1)
        stops = env.stops()
        await bridge.close()
        lines = log.read_text(encoding='utf-8').splitlines() if log.exists() else []
        return (json.loads(lines[0]) if lines else {'client_gone': None, 'run': None}), stops


if __name__ == '__main__':
    unittest.main()
