"""An improver on Google's Antigravity CLI (--improver-cli agy). bin/agy_member.py runs agy in
its improver role: file tools in the harness repository only, no commands and no MCP server; the runner commits its
edits with the message it writes to COMMIT_MESSAGE.txt. Offline: tests/fake_agy.py stands in for agy."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orgbench_preview import __main__ as cli_mod, harness as harness_mod, improver as improver_mod
from orgbench_preview.members import LIST_PRICES, member_cli_path
from orgbench_preview.runner import RunConfig, Runner

ROOT = Path(__file__).resolve().parent.parent
FAKE = ROOT / 'tests' / 'fake_agy.py'
TOY = (ROOT / 'tasks' / 'toy-stats').as_posix()
MODEL = 'gemini-4-carbon-high'


class AgyImproverTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.repo = base / 'run' / 'harness'
        harness_mod.init(self.repo)
        self.state = base / 'run' / 'state'
        self.state.mkdir(parents=True)
        self.log = base / 'fake-agy.jsonl'
        self.env = mock.patch.dict(os.environ, {'ORGBENCH_AGY': str(FAKE), 'FAKE_AGY_LOG': str(self.log),
                                                'ANTHROPIC_AUTH_TOKEN': 'secret'})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def improve(self, prompt):
        return improver_mod.run(self.repo, MODEL, 'subscription', self.state, prompt, 60,
                                Path(self.tmp.name) / 'improve.jsonl', cli=member_cli_path('agy'))

    def calls(self):
        return [json.loads(x) for x in self.log.read_text(encoding='utf-8').splitlines() if x.strip()]

    def head_files(self):
        return harness_mod.git(self.repo, 'ls-tree', '-r', '--name-only', 'HEAD').split()

    def test_the_agy_improver_has_file_tools_in_the_harness_only(self):
        self.improve('Improve the harness.')
        call = self.calls()[0]
        self.assertEqual(call['role'], 'improver')
        self.assertEqual(Path(call['cwd']).resolve(), self.repo.resolve())
        args = call['args']
        self.assertEqual(args[args.index('--agent') + 1], 'improver')
        self.assertEqual(args[args.index('--model') + 1], MODEL)
        self.assertEqual(call['anthropic_vars'], [])
        self.assertEqual(call['mcp_config'], {'mcpServers': {}})
        tools = [line.strip()[2:] for line in call['agents']['improver'].splitlines() if line.startswith('  - ')]
        self.assertEqual(tools, ['view_file', 'list_dir', 'find_by_name', 'grep_search', 'write_to_file',
                                 'replace_file_content', 'multi_replace_file_content', 'finish'])
        settings = call['settings']
        self.assertFalse(settings['allowNonWorkspaceAccess'])
        self.assertIn('command(*)', settings['permissions']['deny'])
        self.assertEqual(settings['permissions']['allow'], ['write_file(%s)' % self.repo.resolve().as_posix()])
        # the wrapper's own setup in the workspace stays out of the harness versions
        self.assertTrue((self.repo / '.agents').is_dir())
        self.assertFalse(any(f.startswith('.agents/') for f in self.head_files()))
        self.assertFalse(harness_mod.dirty(self.repo))

    def test_the_runner_commits_the_edits_with_the_improvers_message(self):
        before = harness_mod.head(self.repo)
        outcome = self.improve('FAKE-AGY-EDIT')
        self.assertTrue(outcome['committed'])
        self.assertEqual((outcome['cli'], outcome['runner_commit'], outcome['message_source']), ('agy', True, 'file'))
        self.assertNotEqual(harness_mod.head(self.repo), before)
        self.assertEqual(harness_mod.git(self.repo, 'log', '-1', '--format=%s').strip(),
                         'fake improver: one line added to member.md')
        self.assertNotIn('COMMIT_MESSAGE.txt', self.head_files())
        self.assertFalse(any(f.startswith('.agents/') for f in self.head_files()))
        self.assertIn('fake improver: test after every change', harness_mod.git(self.repo, 'show', 'HEAD:member.md'))
        self.assertFalse((self.repo / 'COMMIT_MESSAGE.txt').exists())
        self.assertFalse(outcome['left_uncommitted_changes'])
        self.assertEqual(outcome['denied_git'], [])

    def test_a_write_agy_denies_is_a_failed_improvement_not_an_empty_one(self):
        # 2026-12-07 shed smoke: print-mode agy denied every write of the Carbon improver and ended with status
        # SUCCESS and no answer, so the improvement read as one that chose to change nothing (exit 0, no commit)
        before = harness_mod.head(self.repo)
        outcome = self.improve('FAKE-AGY-WRITE-OUTSIDE')
        self.assertNotEqual(outcome['exit'], 0)
        self.assertFalse(outcome['committed'])
        self.assertEqual(harness_mod.head(self.repo), before)
        self.assertFalse((self.repo.parent / 'outside.txt').exists())

    def test_killed_at_the_limit_after_writing_its_message_its_edits_are_committed(self):
        # 2026-12-07 shed smoke (registration 02): the Carbon improver wrote its edits and COMMIT_MESSAGE.txt, then was
        # killed at the time limit while re-reading its own files, and everything was stashed. Its message says the
        # change is done, as a Claude improver's git commit does, so its edits are committed; without a message a
        # killed improver's edits are still stashed.
        os.environ['FAKE_AGY_PID'] = str(Path(self.tmp.name) / 'fake-agy.pid')
        before = harness_mod.head(self.repo)
        outcome = improver_mod.run(self.repo, MODEL, 'subscription', self.state, 'FAKE-AGY-EDIT FAKE-AGY-SLOW', 8,
                                   Path(self.tmp.name) / 'improve.jsonl', cli=member_cli_path('agy'))
        self.assertEqual(outcome['exit'], 'killed at 8 s')
        self.assertTrue(outcome['committed'])
        self.assertTrue(outcome['committed_after_kill'])
        self.assertEqual((outcome['runner_commit'], outcome['message_source']), (True, 'file'))
        self.assertEqual(harness_mod.git(self.repo, 'log', '-1', '--format=%s').strip(),
                         'fake improver: one line added to member.md')
        self.assertIn('fake improver: test after every change', harness_mod.git(self.repo, 'show', 'HEAD:member.md'))
        self.assertNotEqual(harness_mod.head(self.repo), before)
        self.assertFalse(outcome['left_uncommitted_changes'])
        before = harness_mod.head(self.repo)
        outcome = improver_mod.run(self.repo, MODEL, 'subscription', self.state, 'FAKE-AGY-EDIT-NOMSG FAKE-AGY-SLOW', 8,
                                   Path(self.tmp.name) / 'improve2.jsonl', cli=member_cli_path('agy'))
        self.assertEqual(outcome['exit'], 'killed at 8 s')
        self.assertFalse(outcome['committed'])
        self.assertFalse(outcome.get('committed_after_kill', False))
        self.assertTrue(outcome['left_uncommitted_changes'])
        self.assertEqual(harness_mod.head(self.repo), before)

    def test_without_a_message_the_final_answer_is_the_commit_message(self):
        outcome = self.improve('FAKE-AGY-EDIT-NOMSG')
        self.assertTrue(outcome['committed'])
        self.assertEqual((outcome['runner_commit'], outcome['message_source']), (True, 'final_answer'))
        self.assertEqual(harness_mod.git(self.repo, 'log', '-1', '--format=%s').strip(), 'Done.')

    def test_no_edits_no_commit_and_a_failed_launch_commits_nothing(self):
        before = harness_mod.head(self.repo)
        outcome = self.improve('Nothing to change.')
        self.assertFalse(outcome['committed'])
        self.assertFalse(outcome['runner_commit'])
        self.assertEqual(harness_mod.head(self.repo), before)
        # edits made by a launch that ends with an error are not used, as with a Claude improver that did not commit
        outcome = self.improve('FAKE-AGY-EDIT FAKE-AGY-ERROR: quota exceeded')
        self.assertNotEqual(outcome['exit'], 0)
        self.assertFalse(outcome['committed'])
        self.assertFalse(outcome['runner_commit'])
        self.assertTrue(outcome['left_uncommitted_changes'])
        self.assertEqual(harness_mod.head(self.repo), before)
        self.assertFalse((self.repo / 'COMMIT_MESSAGE.txt').exists())
        self.assertFalse(harness_mod.dirty(self.repo))

    def test_the_prompt_asks_an_agy_improver_for_a_message_file_and_a_claude_improver_for_git(self):
        captured = []

        def fake_run(repo, model, route, state_dir, prompt, seconds, log, resume_session=None, cli=None):
            captured.append((prompt, cli))
            head = harness_mod.head(repo)
            return {'commit_before': head, 'commit_after': head, 'committed': False}

        for name, cli in (('agy', 'agy'), ('claude', None)):
            runner = Runner(RunConfig(mode='joint-clear', tasks=[TOY], model='m',
                                      run_dir=str(Path(self.tmp.name) / ('r-' + name)), improver_cli=cli,
                                      improver_model=MODEL if cli else 'claude-opus-5-5'))
            runner.start()
            with mock.patch('orgbench_preview.improver.run', fake_run):
                runner.improve([], 'g1', 'the next task')
        (agy_prompt, agy_cli), (claude_prompt, claude_cli) = captured
        self.assertTrue(agy_cli.endswith('bin/agy_member.py'))
        self.assertIsNone(claude_cli)
        self.assertIn('COMMIT_MESSAGE.txt', agy_prompt)
        self.assertNotIn('git add -A', agy_prompt)
        self.assertIn('git add -A', claude_prompt)
        self.assertNotIn('COMMIT_MESSAGE.txt', claude_prompt)

    def test_the_command_line_checks_the_claude_route_only_when_a_claude_process_runs(self):
        base = ['run', '--mode', 'joint-clear', '--tasks', TOY, '--member-cli', 'agy', '--model',
                'gemini-4-hydrogen-high']
        with mock.patch.object(cli_mod.route, 'status', return_value={'ok': False}) as status, \
                mock.patch.object(cli_mod.Runner, 'run', return_value=Path(self.tmp.name)):
            code = cli_mod.main(base + ['--run-dir', str(Path(self.tmp.name) / 'a'), '--improver-cli', 'agy',
                                        '--improver-model', MODEL])
            self.assertEqual((code, status.call_count), (0, 0))
            code = cli_mod.main(base + ['--run-dir', str(Path(self.tmp.name) / 'b')])   # a Claude Code improver
            self.assertEqual((code, status.call_count), (2, 1))

    def test_carbon_has_list_prices(self):
        for effort in ('low', 'medium', 'high'):
            self.assertEqual(LIST_PRICES['gemini-4-carbon-%s' % effort], (4.0, 20.0, 0.2, 0.0))


if __name__ == '__main__':
    unittest.main()
