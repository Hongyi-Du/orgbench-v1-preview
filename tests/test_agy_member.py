"""Members on Google's Antigravity CLI (bin/agy_member.py, --member-cli agy). The person, 2026-11-27: 「你可以试一下用
那个哈基米跑，用哈基米加一些 Gravity 的 CLI 的 agent 来跑实验…你用那个氢吧」. The wrapper takes Claude Code's command
line from OrgAgent, runs agy, and writes Claude-style stream-json. Offline: tests/fake_agy.py stands in for agy."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path

from orgbench_preview.members import (LIST_PRICES, member_cli_path, route_error, route_refused, stream_usage,
                                      launch_ending)

ROOT = Path(__file__).resolve().parent.parent
WRAPPER = ROOT / 'bin' / 'agy_member.py'
FAKE = ROOT / 'tests' / 'fake_agy.py'
MODEL = 'gemini-4-hydrogen-high'
# one fake launch: input 1000, output 100, cache read 2000 at Hydrogen's list prices
LAUNCH_COST = (1000 * 1.5 + 100 * 7.5 + 2000 * 0.075) / 1e6


class AgyMemberTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        base = Path(self.folder.name)
        self.workspace = base / 'members' / 'r1'
        self.workspace.mkdir(parents=True)
        self.log = base / 'fake-agy.jsonl'
        self.stream = base / 'stream.jsonl'
        self.mcp = self.workspace / 'orgbench-mcp.json'
        self.mcp.write_text(json.dumps({'mcpServers': {'env': {
            'type': 'stdio', 'command': 'python', 'args': ['-I', 'orgbench_mcp.py', 'r1'],
            'env': {'ORGBENCH_EXEC_PORT': '5555', 'ORGBENCH_EXEC_TOKEN': 't'}}}}), encoding='utf-8')

    def tearDown(self):
        self.folder.cleanup()

    def launch(self, prompt: str, session: str, resume: bool = False, wait: bool = True, extra_env=None):
        args = [sys.executable, '-I', '-S', '-B', '-X', 'utf8', str(WRAPPER), '-p', '--model', MODEL,
                '--setting-sources', 'project', '--strict-mcp-config', '--mcp-config', self.mcp.as_posix(),
                '--permission-mode', 'acceptEdits', '--output-format', 'stream-json', '--verbose'] + (
            ['--resume', session] if resume else ['--session-id', session]) + [
            '--allowedTools', 'mcp__env__run', '--disallowedTools', 'WebFetch']
        env = dict(os.environ, ORGBENCH_AGY=str(FAKE), FAKE_AGY_LOG=str(self.log), ANTHROPIC_AUTH_TOKEN='secret',
                   **(extra_env or {}))
        out = self.stream.open('ab')
        proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=out, stderr=subprocess.PIPE, cwd=self.workspace,
                                env=env)
        proc.stdin.write(prompt.encode('utf-8'))
        proc.stdin.close()
        if not wait:
            return proc, out
        proc.wait(timeout=60)
        proc.stderr.close()
        out.close()
        return proc, None

    def events(self):
        return [json.loads(line) for line in self.stream.read_text(encoding='utf-8').splitlines() if line.strip()]

    def calls(self):
        return [json.loads(line) for line in self.log.read_text(encoding='utf-8').splitlines()]

    def test_a_launch_reads_as_a_claude_launch_and_a_resume_continues_the_conversation(self):
        session = str(uuid.uuid4())
        proc, _ = self.launch('Hello, team member.', session)
        self.assertEqual(proc.returncode, 0)
        events = self.events()
        self.assertEqual((events[0]['type'], events[0]['subtype'], events[0]['session_id']), ('system', 'init', session))
        texts = [c['text'] for e in events if e['type'] == 'assistant' for c in e['message']['content']
                 if c['type'] == 'text']
        self.assertEqual(texts, ['Done.\n'])
        tools = [c['name'] for e in events if e['type'] == 'assistant' for c in e['message']['content']
                 if c['type'] == 'tool_use']
        self.assertEqual(tools, ['call_mcp_tool'])
        result = events[-1]
        self.assertEqual((result['type'], result['is_error'], result['session_id']), ('result', False, session))
        self.assertEqual(result['usage']['input_tokens'], 1000)
        self.assertEqual(result['usage']['cache_read_input_tokens'], 2000)
        self.assertAlmostEqual(result['total_cost_usd'], LAUNCH_COST, places=6)
        first_conversation = result['agy']['conversation_id']
        # the agent resumes its session: the same agy conversation, and the session's cost adds up
        proc, _ = self.launch('Keep going.', session, resume=True)
        calls = self.calls()
        self.assertNotIn('--conversation', calls[0]['args'])
        self.assertEqual(calls[1]['args'][calls[1]['args'].index('--conversation') + 1], first_conversation)
        self.assertEqual(calls[1]['prompt'], 'Keep going.')
        last = self.events()[-1]
        self.assertAlmostEqual(last['total_cost_usd'], 2 * LAUNCH_COST, places=6)
        usage = stream_usage([self.stream])
        self.assertEqual((usage['input_tokens'], usage['output_tokens'], usage['results']), (2000, 200, 2))
        self.assertAlmostEqual(usage['cost_usd_cli'], 2 * LAUNCH_COST, places=4)
        self.assertEqual(usage['models_returned'], {MODEL: 4})

    def test_the_member_reaches_only_the_environment_and_its_own_folder(self):
        self.launch('Hello.', str(uuid.uuid4()))
        call = self.calls()[0]
        home = self.workspace.parent / '.agy-home-r1'
        # the user's Antigravity configuration is not loaded: the member has a home of its own
        self.assertEqual(Path(call['userprofile']), home)
        self.assertEqual(Path(call['home']), home)
        self.assertEqual(call['auto_update_off'], 'true')
        self.assertEqual(call['anthropic_vars'], [])
        args = call['args']
        self.assertEqual(args[args.index('--agent') + 1], 'member')
        self.assertEqual(args[args.index('--model') + 1], MODEL)
        server = call['mcp_config']['mcpServers']['env']
        self.assertEqual(server, {'command': 'python', 'args': ['-I', 'orgbench_mcp.py', 'r1'],
                                  'env': {'ORGBENCH_EXEC_PORT': '5555', 'ORGBENCH_EXEC_TOKEN': 't'}})
        tools = [line.strip()[2:] for line in call['agent_md'].splitlines() if line.startswith('  - ')]
        self.assertEqual(tools, ['wait', 'finish'])         # no file tools on this computer (2026-12-12)
        for absent in ('search_web', 'read_url_content', 'run_command', 'invoke_subagent', 'define_subagent',
                       'browser_subagent', 'open_browser_url', 'call_mcp_tool'):
            self.assertNotIn(absent, tools)
        settings = call['settings']
        self.assertFalse(settings['allowNonWorkspaceAccess'])
        self.assertEqual(settings['permissions']['allow'], ['mcp(env/*)'])
        for rule in ('command(*)', 'read_url(*)', 'execute_url(*)', 'download_url(*)',
                     'read_file(%s)' % (ROOT / 'tasks').as_posix()):
            self.assertIn(rule, settings['permissions']['deny'])
        self.assertFalse(str(Path(args[args.index('--settings') + 1]).resolve()).startswith(str(self.workspace)))

    def test_the_reader_reads_its_folder_and_writes_nothing(self):
        # the part-list scripts ask a model about files in its folder (2026-12-12: without this role they got the
        # member's tools, none of which reads a file, and no answer)
        self.launch('Hello.', str(uuid.uuid4()), extra_env={'ORGBENCH_AGY_ROLE': 'reader'})
        call = self.calls()[0]
        self.assertEqual(call['args'][call['args'].index('--agent') + 1], 'reader')
        self.assertEqual(call['settings']['permissions']['allow'], ['mcp(env/*)'])
        text = (self.workspace / '.agents' / 'agents' / 'reader' / 'agent.md').read_text(encoding='utf-8')
        tools = [line.strip()[2:] for line in text.splitlines() if line.startswith('  - ')]
        self.assertEqual(tools, ['view_file', 'list_dir', 'find_by_name', 'grep_search', 'finish'])

    def test_a_denied_write_ends_as_an_error(self):
        # agy's print mode cannot ask for a permission: without an allow rule it denies a write and ends the session
        # with status SUCCESS and no answer, so the member was gone (2026-12-07: 4 of the 48 Terminal-Bench tasks with
        # Neon members). A member no longer has a tool that writes on this computer (2026-12-12); should agy deny
        # something all the same, the launch is an error.
        for marker, path in (('FAKE-AGY-WRITE', self.workspace / 'notes.txt'),
                             ('FAKE-AGY-WRITE-OUTSIDE', self.workspace.parent / 'outside.txt')):
            offset = self.stream.stat().st_size if self.stream.exists() else 0
            proc, _ = self.launch(marker, str(uuid.uuid4()))
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse(path.exists())
            ending = launch_ending(self.stream, offset)
            self.assertEqual((ending['is_error'], ending['terminal_reason']), (True, 'permission_denied'))
            self.assertIn('auto-denied', ending['result'])
            self.assertFalse(route_refused(ending))
            self.assertFalse(route_error(ending))

    def test_errors_end_the_way_the_agent_reads_them(self):
        cases = {'quota exceeded for model gemini-4-hydrogen': ('refused', None),
                 'RESOURCE_EXHAUSTED: weekly limit reached': ('refused', None),
                 'UNAUTHENTICATED: authentication required': ('refused', None),
                 'UNAVAILABLE: the service is temporarily unavailable': ('route_error', None),
                 'the request exceeds the model context window': (None, 'prompt_too_long'),
                 'something odd happened': (None, 'agy_error')}
        for text, (kind, reason) in cases.items():
            with self.subTest(text=text):
                offset = self.stream.stat().st_size if self.stream.exists() else 0
                proc, _ = self.launch('FAKE-AGY-ERROR: %s' % text, str(uuid.uuid4()))
                self.assertNotEqual(proc.returncode, 0)
                ending = launch_ending(self.stream, offset)
                self.assertTrue(ending['is_error'])
                self.assertEqual(route_refused(ending), kind == 'refused')
                self.assertEqual(route_error(ending), kind == 'route_error')
                if reason:
                    self.assertEqual(ending['terminal_reason'], reason)
        offset = self.stream.stat().st_size
        proc, _ = self.launch('FAKE-AGY-CRASH', str(uuid.uuid4()))
        ending = launch_ending(self.stream, offset)
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual((ending['is_error'], ending['terminal_reason']), (True, 'agy_no_result'))
        self.assertIn('failed to construct executor', ending['result'])

    @unittest.skipUnless(os.name == 'nt', 'the kill-on-close job is Windows only')
    def test_a_member_stopped_by_the_agent_leaves_nothing_running(self):
        """OrgAgent stops a member with terminate(): on Windows that ends only the wrapper's own process, so without
        the job object agy would keep working (and spending) after the time limit."""
        import ctypes
        pid_file = Path(self.folder.name) / 'fake.pid'
        proc, out = self.launch('FAKE-AGY-SLOW', str(uuid.uuid4()), wait=False,
                                extra_env={'FAKE_AGY_PID': str(pid_file)})
        try:
            for _ in range(100):
                if pid_file.exists() and pid_file.read_text(encoding='utf-8').strip():
                    break
                time.sleep(0.1)
            child = int(pid_file.read_text(encoding='utf-8'))
            self.assertTrue(alive(child))
            proc.terminate()
            proc.wait(timeout=20)
            for _ in range(50):
                if not alive(child):
                    break
                time.sleep(0.1)
            self.assertFalse(alive(child), proc.stderr.read().decode('utf-8', 'replace')[-800:])
        finally:
            out.close()
            if proc.poll() is None:
                proc.kill()
            proc.stderr.close()
            if pid_file.exists() and alive(int(pid_file.read_text(encoding='utf-8') or 0)):
                subprocess.run(['taskkill', '/PID', pid_file.read_text(encoding='utf-8'), '/T', '/F'],
                               capture_output=True)

    def test_the_run_option_names_the_wrapper_and_the_prices(self):
        self.assertEqual(member_cli_path('agy'), WRAPPER.as_posix())
        self.assertIsNone(member_cli_path('claude'))
        self.assertIsNone(member_cli_path(None))
        self.assertEqual(LIST_PRICES['gemini-4-hydrogen-xhigh'], (1.5, 7.5, 0.075, 0.0))
        self.assertEqual(LIST_PRICES['gemini-4-argon-high'], (2.0, 10.0, 0.1, 0.0))
        # Neon, the model the plan offers from 2026-11-18 (agy models, 2026-12-05): every effort agy lists is priced
        for effort in ('low', 'medium', 'high', 'xhigh'):
            self.assertEqual(LIST_PRICES['gemini-4-neon-%s' % effort], (3.0, 15.0, 0.15, 0.0))


def alive(pid: int) -> bool:
    import ctypes
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.OpenProcess.restype = ctypes.c_void_p
    handle = kernel32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        kernel32.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code))
        return code.value == 259                                 # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(ctypes.c_void_p(handle))


if __name__ == '__main__':
    unittest.main()
