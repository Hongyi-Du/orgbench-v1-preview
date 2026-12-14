"""The agent keeps the team's shared folder at the end of an attempt (agent/team.tgz)."""
import asyncio
import importlib.util
import io
import tarfile
import tempfile
import types
import unittest
from pathlib import Path

HARBOR = importlib.util.find_spec('harbor') is not None


class Environment:
    """Stands in for Harbor's environment: answers the packing command with a size and hands out an archive."""

    def __init__(self, stdout):
        self.stdout, self.commands = stdout, []

    async def exec(self, command, user=None, timeout_sec=None):
        self.commands.append(command)
        return types.SimpleNamespace(return_code=0, stdout=self.stdout, stderr='')

    async def download_file(self, source, target):
        Path(target).write_bytes(b'archive of ' + source.encode())


@unittest.skipUnless(HARBOR, 'orgbench_preview.agents.org needs Harbor')
class TeamFolderTest(unittest.TestCase):
    def keep(self, stdout):
        from orgbench_preview.agents.org import OrgAgent
        with tempfile.TemporaryDirectory() as folder:
            environment = Environment(stdout)
            result = asyncio.run(OrgAgent._keep_team_folder(object.__new__(OrgAgent), environment, Path(folder)))
            return result, environment.commands, sorted(p.name for p in Path(folder).iterdir())

    def test_the_folder_is_kept(self):
        result, commands, files = self.keep('4096\n')
        self.assertEqual((result, files), ({'bytes': 4096, 'kept': True}, ['team.tgz']))
        self.assertIn('-C /orgbench team', commands[0])

    def test_a_huge_one_is_not(self):
        result, _, files = self.keep('20000001\n')
        self.assertEqual((result, files), ({'bytes': 20000001, 'kept': False}, []))

    def test_a_failure_is_recorded_and_does_not_end_the_attempt(self):
        result, _, files = self.keep('')
        self.assertEqual((result['kept'], files), (False, []))
        self.assertIn('error', result)

    def test_the_runner_reads_it(self):
        from orgbench_preview.agents import org
        self.assertIn('team_folder', org.RUNNER_KEYS)


class FeedbackTest(unittest.TestCase):
    def test_the_improver_reads_the_team_folder(self):
        from orgbench_preview import improver
        with tempfile.TemporaryDirectory() as folder:
            trial = Path(folder) / 'trial'
            (trial / 'agent' / 'members').mkdir(parents=True)
            (trial / 'verifier').mkdir()
            (trial / 'verifier' / 'results.json').write_text('{"hidden": "test names"}', encoding='utf-8')
            files = {'team/plan.md': b'r1: parser', 'team/cases/a: b.txt': b'### x', 'team/big.txt': b'x' * 300_000,
                     'team/tool.bin': bytes([0, 1]), '../outside.txt': b'x', 'other/notes.md': b'x'}
            with tarfile.open(trial / 'agent' / 'team.tgz', 'w:gz') as tar:
                for name, data in files.items():
                    info = tarfile.TarInfo(name)
                    info.size = len(data)
                    tar.addfile(info, io.BytesIO(data))
            repo = Path(folder) / 'harness'
            repo.mkdir()
            target = improver.write_feedback(repo, 'a000', {'trial_dir': str(trial), 'reward': 0.5}, 'the task')
            found = sorted(p.relative_to(target).as_posix() for p in target.rglob('*') if p.is_file())
            self.assertEqual(found, ['summary.json', 'task.md', 'team/cases/a_ b.txt', 'team/plan.md'])
            self.assertFalse((Path(folder) / 'outside.txt').exists())
            self.assertNotIn('hidden', ''.join(p.read_text(encoding='utf-8') for p in target.rglob('*') if p.is_file()))
            self.assertIn('team/', improver.feedback_lines(['a000']))


if __name__ == '__main__':
    unittest.main()
