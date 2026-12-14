"""How the improver commits (2026-12-05 rule-learning run: improvers wrote `cd <repo> && git ...` or `git -C <repo> ...`,
which the `Bash(git <sub>:*)` allowlist refuses without asking; 6 of 28 improvements were stashed and never used).
The prompt now says to start each git command with `git`, and settle() records the refused git add/commit commands."""
import json
import tempfile
import unittest
from pathlib import Path

from orgbench_preview import harness as harness_mod, improver
from orgbench_preview.runner import RunConfig, Runner

ROOT = Path(__file__).resolve().parent.parent
TOY = (ROOT / 'tasks' / 'toy-stats').as_posix()
DENIED = 'Permission for this tool use was denied. It requires approval, and this session has no approval surface.'


def event(role, part):
    return json.dumps({'type': role, 'message': {'role': role, 'content': [part]}})


def bash(call_id, command):
    return event('assistant', {'type': 'tool_use', 'id': call_id, 'name': 'Bash', 'input': {'command': command}})


def result(call_id, content):
    return event('user', {'type': 'tool_result', 'tool_use_id': call_id, 'content': content})


LOG_LINES = [
    bash('t1', 'git -C "S:/x/harness" add -A'),
    result('t1', DENIED),
    bash('t2', 'git add -A'),
    result('t2', ''),
    bash('t3', 'cd "S:/x/harness" && git commit -q -m "Gen 2: shared tree\n\nwhy"'),
    result('t3', [{'type': 'text', 'text': DENIED}]),
    bash('t4', 'python -c "print(1)"'),
    result('t4', DENIED),
    'not json',
]
EXPECTED = ['git -C "S:/x/harness" add -A', 'cd "S:/x/harness" && git commit -q -m "Gen 2: shared tree']


class ImproverCommitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = Path(self.tmp.name) / 'after-a001.jsonl'
        self.log.write_text('\n'.join(LOG_LINES) + '\n', encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def test_prompt_says_to_start_git_commands_with_git(self):
        # since 2026-12-07 the commit step is chosen by the improver CLI; a Claude Code improver (cli None) commits
        # itself with git
        step = improver.commit_step(None)
        self.assertIn('{commit_step}', improver.PROMPT)
        self.assertIn('no `cd ... &&`', step)
        self.assertIn('no `git -C`', step)
        self.assertIn('`git add -A`', step)

    def test_denied_git_commands_lists_refused_add_and_commit_only(self):
        self.assertEqual(improver.denied_git_commands(self.log), EXPECTED)
        self.assertEqual(improver.denied_git_commands(Path(self.tmp.name) / 'missing.jsonl'), [])

    def test_settle_records_refused_commits_and_stashes_the_changes(self):
        runner = Runner(RunConfig(mode='joint-clear', tasks=[TOY], model='m',
                                  run_dir=str(Path(self.tmp.name) / 'run')))
        runner.start()
        before = harness_mod.head(runner.repo)
        (runner.repo / 'NOTES.md').write_text('# notes\nleft uncommitted\n', encoding='utf-8')
        outcome = improver.settle(runner.repo, before, {'exit': 0, 'seconds': 1.0, 'session': None,
                                                         'log': str(self.log)})
        self.assertTrue(outcome['left_uncommitted_changes'])
        self.assertFalse(outcome['committed'])
        self.assertEqual(outcome['denied_git'], EXPECTED)


if __name__ == '__main__':
    unittest.main()
