"""Rules on the exec bridge: refused and held commands never reach the environment, approvals go through the bridge's
review requests, and the MCP server offers the approval tools only when asked to."""
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from orgbench_preview import rules as rules_mod
from orgbench_preview.exec_bridge import ExecBridge
from orgbench_preview.rules import RuleEngine

ROOT = Path(__file__).resolve().parent.parent


class Result:
    def __init__(self, stdout='', stderr=None, return_code=0):
        self.stdout, self.stderr, self.return_code = stdout, stderr, return_code


class Recorder:
    """Fake environment: records member commands (anything that is not the bridge's own stop or upload)."""

    def __init__(self):
        self.commands = []

    async def exec(self, command, timeout_sec=None, user=None):
        if '/environ' not in command and user != 'root':
            self.commands.append(command)
        return Result('ran\n' if '/environ' not in command else 'orgbench-stop: 0\n')

    async def upload_file(self, local, remote):
        return None


async def call(bridge, **request):
    reader, writer = await asyncio.open_connection('127.0.0.1', bridge.port)
    writer.write((json.dumps(dict(token=bridge.token, **request)) + '\n').encode('utf-8'))
    await writer.drain()
    reply = json.loads((await reader.read()).decode('utf-8'))
    writer.close()
    return reply


class BridgeRulesTest(unittest.TestCase):
    def test_refused_held_approved(self):
        rules, errors = rules_mod.load(json.dumps({'rules': [
            {'id': 'no-heredoc', 'kind': 'deny', 'tool': 'run', 'text': 'no heredocs', 'match': '<<'},
            {'id': 'gate', 'kind': 'approval', 'tool': 'run', 'text': 'ask', 'match': 'pytest'}]}))
        self.assertEqual(errors, [])

        async def scenario(log):
            env = Recorder()
            bridge = await ExecBridge(env, ['r1', 'r2'], '/app', log,
                                      engine=RuleEngine(rules, ['r1', 'r2'], 0.0)).start()
            out = {'denied': await call(bridge, member='r1', command="cat > a.py <<'EOF'\nx\nEOF")}
            out['held'] = await call(bridge, member='r1', command='pytest -q')
            out['own'] = await call(bridge, member='r1', command='', op='approve', request='q1')
            out['reviews'] = await call(bridge, member='r2', command='', op='reviews')
            out['approve'] = await call(bridge, member='r2', command='', op='approve', request='q1', note='go')
            out['ran'] = await call(bridge, member='r1', command='pytest -q')
            out['write'] = await call(bridge, member='r2', command='cat << is fine here', tool='write_file',
                                      path='src/a.py', stdin_b64='eA==')
            await bridge.close()
            return env, out

        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / 'commands.jsonl'
            env, out = asyncio.run(scenario(log))
            entries = [json.loads(line) for line in log.read_text(encoding='utf-8').splitlines()]
        self.assertEqual(out['denied']['return_code'], rules_mod.DENIED_CODE)
        self.assertIn('rule no-heredoc', out['denied']['stderr'])
        self.assertEqual(out['held']['return_code'], rules_mod.HELD_CODE)
        self.assertIn('request q1', out['held']['stderr'])
        self.assertEqual(out['own']['return_code'], 1)
        self.assertIn('q1 from r1', out['reviews']['stdout'])
        self.assertEqual(out['approve']['return_code'], 0)
        self.assertEqual((out['ran']['return_code'], out['ran']['stdout']), (0, 'ran\n'))
        self.assertEqual(out['write']['return_code'], 0)   # the heredoc rule is for run, not for write_file
        ran = [c for c in env.commands if 'pytest' in c or '<<' in c]
        self.assertEqual(len(ran), 2)                       # the approved pytest and the file write, nothing else
        self.assertTrue(any('ORGBENCH_MEMBER=r1' in c for c in env.commands))
        actions = [(e.get('rule'), e.get('rule_action')) for e in entries if e.get('rule')]
        self.assertEqual(actions, [('no-heredoc', 'deny'), ('gate', 'hold'), ('gate', 'approved')])
        self.assertEqual([e.get('op') for e in entries if e.get('op')], ['approve', 'reviews', 'approve'])

    def test_no_engine_means_no_reviews(self):
        async def scenario(log):
            bridge = await ExecBridge(Recorder(), ['r1'], '/app', log).start()
            reply = await call(bridge, member='r1', command='', op='reviews')
            await bridge.close()
            return reply

        with tempfile.TemporaryDirectory() as tmp:
            reply = asyncio.run(scenario(Path(tmp) / 'c.jsonl'))
        self.assertIn('no enforced rules', reply['stdout'])


class McpReviewToolsTest(unittest.TestCase):
    def tools(self, review: bool) -> list[str]:
        env = dict(os.environ, ORGBENCH_EXEC_PORT='1', ORGBENCH_EXEC_TOKEN='t')
        env.pop('ORGBENCH_REVIEW_TOOLS', None)
        if review:
            env['ORGBENCH_REVIEW_TOOLS'] = '1'
        message = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}) + '\n'
        done = subprocess.run([sys.executable, '-I', '-S', '-B', '-X', 'utf8', str(ROOT / 'bin' / 'orgbench_mcp.py'),
                               'r1'], input=message.encode('utf-8'), capture_output=True, env=env, timeout=30)
        return [t['name'] for t in json.loads(done.stdout.decode('utf-8'))['result']['tools']]

    def test_review_tools_only_when_asked(self):
        self.assertEqual(self.tools(False), ['run', 'write_file'])
        self.assertEqual(self.tools(True), ['run', 'write_file', 'reviews', 'approve', 'reject'])


if __name__ == '__main__':
    unittest.main()
