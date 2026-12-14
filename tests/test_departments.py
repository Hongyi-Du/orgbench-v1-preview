"""Departments on the bridge, in the MCP server, in pipeline.json and in the prompts."""
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from orgbench_preview import finance, harness
from orgbench_preview.exec_bridge import ExecBridge
from orgbench_preview.members import department_members, mcp_config, member_args, render_prompt
from tests.test_bridge_rules import Recorder, call

ROOT = Path(__file__).resolve().parent.parent


class BridgeDepartmentsTest(unittest.TestCase):
    def test_usage_audit_log_and_outputs(self):
        meter = finance.Meter({'tokens': 100}, 10)
        meter.set_tokens({'total_tokens': 42})
        roster = {'r1': 'work', 'f1': 'finance', 'a1': 'audit'}

        async def scenario(folder):
            bridge = await ExecBridge(Recorder(), list(roster), '/app', folder / 'commands.jsonl',
                                      departments=roster, meter=meter,
                                      outputs_path=folder / 'commands-output.jsonl').start()
            out = {'run': await call(bridge, member='r1', command='pytest -q')}
            out['write'] = await call(bridge, member='r1', command='cat > x', tool='write_file', path='src/x.py',
                                      stdin_b64='eA==')
            out['usage'] = await call(bridge, member='r1', command='', op='usage')
            out['log_worker'] = await call(bridge, member='r1', command='', op='audit_log')
            out['log'] = await call(bridge, member='a1', command='', op='audit_log', filter_member='r1')
            out['one'] = await call(bridge, member='a1', command='', op='audit_log', entry=1)
            out['none'] = await call(bridge, member='a1', command='', op='audit_log', entry=9)
            outputs = list(bridge.outputs)
            await bridge.close()
            return out, outputs

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            out, outputs = asyncio.run(scenario(folder))
            logged = [json.loads(x) for x in (folder / 'commands-output.jsonl').read_text('utf-8').splitlines()]
            entries = [json.loads(x) for x in (folder / 'commands.jsonl').read_text('utf-8').splitlines()]
        self.assertIn('tokens: 42.00 of 100 (42% of budget)', out['usage']['stdout'])
        self.assertEqual(out['log_worker']['return_code'], 126)               # audit_log is the auditors' tool
        self.assertIn('2 commands so far; 2 match (member=r1', out['log']['stdout'])
        self.assertIn('pytest -q', out['log']['stdout'])
        self.assertIn('write_file exit 0: src/x.py', out['log']['stdout'])
        self.assertIn('--- stdout ---\nran', out['one']['stdout'])
        self.assertIn('No entry', out['none']['stdout'])
        self.assertEqual([o['command'] for o in logged], ['pytest -q', 'cat > x'])
        self.assertEqual(logged, outputs)
        self.assertEqual({e.get('department') for e in entries}, {'work', 'audit'})

    def test_no_meter_no_outputs(self):
        async def scenario(folder):
            bridge = await ExecBridge(Recorder(), ['r1'], '/app', folder / 'c.jsonl').start()
            usage = await call(bridge, member='r1', command='', op='usage')
            await call(bridge, member='r1', command='ls')
            await bridge.close()
            return usage, bridge.outputs

        with tempfile.TemporaryDirectory() as tmp:
            usage, outputs = asyncio.run(scenario(Path(tmp)))
            entries = [json.loads(x) for x in (Path(tmp) / 'c.jsonl').read_text('utf-8').splitlines()]
        self.assertIn('no budget', usage['stdout'])
        self.assertEqual(outputs, [])
        self.assertNotIn('department', entries[-1])                            # plain runs log as before


class McpDepartmentToolsTest(unittest.TestCase):
    def tools(self, extra: str) -> list[str]:
        env = dict(os.environ, ORGBENCH_EXEC_PORT='1', ORGBENCH_EXEC_TOKEN='t', ORGBENCH_TOOLS=extra)
        env.pop('ORGBENCH_REVIEW_TOOLS', None)
        message = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}) + '\n'
        done = subprocess.run([sys.executable, '-I', '-S', '-B', '-X', 'utf8', str(ROOT / 'bin' / 'orgbench_mcp.py'),
                               'a1'], input=message.encode('utf-8'), capture_output=True, env=env, timeout=30)
        return [t['name'] for t in json.loads(done.stdout.decode('utf-8'))['result']['tools']]

    def test_tools_by_department(self):
        self.assertEqual(self.tools(''), ['run', 'write_file'])
        self.assertEqual(self.tools('usage,audit_log'), ['run', 'write_file', 'usage', 'audit_log'])
        self.assertEqual(self.tools('reviews,approve,reject,usage'),
                         ['run', 'write_file', 'reviews', 'approve', 'reject', 'usage'])
        config = mcp_config('a1', {'ORGBENCH_EXEC_PORT': 1}, 'python', review_tools=True, extra_tools=['audit_log'])
        self.assertEqual(config['mcpServers']['env']['env']['ORGBENCH_TOOLS'], 'reviews,approve,reject,audit_log')
        args = member_args('claude', 'm', 'a1', 's', None, None, [], mcp_config_path='x.json',
                           extra_tools=['usage', 'audit_log'])
        self.assertIn('mcp__env__audit_log', args)
        self.assertNotIn('mcp__env__reviews', args)


class PipelineDepartmentsTest(unittest.TestCase):
    def test_pipeline_json(self):
        pipeline, errors = harness.load_pipeline(json.dumps({'members': 2, 'departments': {
            'finance': 1, 'audit': {'members': 2, 'role': 'Check twice.'}}}))
        self.assertEqual(errors, [])
        self.assertEqual(pipeline['departments'], {'finance': {'members': 1, 'role': ''},
                                                   'audit': {'members': 2, 'role': 'Check twice.'}})
        _, errors = harness.load_pipeline(json.dumps({'departments': {'sales': 1, 'audit': 3}}))
        self.assertEqual(len(errors), 2)
        self.assertEqual(harness.load_pipeline('{}')[0]['departments'], {})

    def test_run_option(self):
        base = {'audit': {'members': 1, 'role': 'Check twice.'}}
        self.assertIsNone(harness.parse_departments(None))
        self.assertEqual(harness.parse_departments('none', base), {})
        self.assertEqual(harness.parse_departments('finance,audit', base),
                         {'finance': {'members': 1, 'role': ''}, 'audit': {'members': 1, 'role': 'Check twice.'}})
        self.assertEqual(harness.parse_departments('finance=2'), {'finance': {'members': 2, 'role': ''}})
        with self.assertRaises(ValueError):
            harness.parse_departments('marketing')
        self.assertEqual(department_members('audit', 2), ['a1', 'a2'])


class PromptTest(unittest.TestCase):
    def test_organization_section_only_with_departments(self):
        common = dict(instruction='Do it.', workdir='/app', deadline_epoch=time.time() + 600, member_md='',
                      mcp_tools=True)
        plain = render_prompt('r1', ['r1', 'r2'], **common)
        self.assertIn('# Team', plain)
        self.assertNotIn('# Your organization', plain)
        org = {'work': ['r1', 'r2'], 'finance': ['f1'], 'audit': ['a1']}
        text = render_prompt('f1', ['r1', 'r2', 'f1', 'a1'], org=org, sections=['# Budget\n\nx', ''], **common)
        self.assertIn('- finance department: f1 - keeps the organization within its budget', text)
        self.assertIn('You are f1, in the finance department.', text)
        self.assertLess(text.index('# Budget'), text.index('# Task'))
        self.assertNotIn('# Team', text)


if __name__ == '__main__':
    unittest.main()
