"""The snapshot command of the organization agent, run for real in a small repository (no container, no Harbor run).
The agent module needs Harbor installed, so run this with Harbor's Python."""
import importlib.util
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HARBOR = importlib.util.find_spec('harbor') is not None
if HARBOR:
    from orgbench_preview.agents import org


def bash():
    """Git's own bash on Windows (a plain `bash` there can be WSL's), else the one on PATH."""
    if os.name != 'nt':
        return shutil.which('bash')
    at = Path(subprocess.run(['git', '--exec-path'], capture_output=True, text=True).stdout.strip())
    return next((str(p / 'bin' / 'bash.exe') for p in at.parents if (p / 'bin' / 'bash.exe').exists()), None)


@unittest.skipUnless(HARBOR and bash(), 'needs Harbor and bash')
class SnapshotScript(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.repo, self.out = Path(folder.name) / 'repo', Path(folder.name) / 'snapshots'
        self.repo.mkdir()

    def run_script(self, text):
        return subprocess.run([bash(), '-c', text], capture_output=True, text=True, encoding='utf-8', errors='replace')

    def snapshot(self, ignored='', tracked=()):
        (self.repo / '.gitignore').write_text(ignored, encoding='utf-8', newline='\n')
        for name in ('src.py',) + tuple(tracked):
            (self.repo / name).parent.mkdir(exist_ok=True)
            (self.repo / name).write_text('start\n', encoding='utf-8', newline='\n')
        git = ['git', '-C', str(self.repo), '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'core.autocrlf=false']
        for args in (['init', '-q'], ['add', '-A', '-f'], ['commit', '-q', '-m', 'start']):
            subprocess.run(git + args, check=True, capture_output=True)
        base = org.SNAPSHOT_BASE.format(d=self.out.as_posix(), w=self.repo.as_posix())
        self.assertEqual(self.run_script(base).returncode, 0)
        (self.repo / 'src.py').write_text('changed\n', encoding='utf-8', newline='\n')
        (self.repo / 'new.py').write_text('new\n', encoding='utf-8', newline='\n')
        (self.repo / 'build').mkdir(exist_ok=True)
        (self.repo / 'build' / 'made.o').write_text('object\n', encoding='utf-8', newline='\n')
        got = self.run_script(org.snapshot_script(self.out.as_posix(), self.repo.as_posix(), '000001'))
        self.assertEqual(got.returncode, 0, got.stderr)
        patch = (self.out / '000001.patch').read_text(encoding='utf-8')
        status = subprocess.run(git + ['diff', '--cached', '--name-only'], capture_output=True, text=True).stdout
        self.assertEqual(status, '', "the members' own index is untouched")
        return sorted(x.split(' b/')[-1] for x in patch.splitlines() if x.startswith('diff --git '))

    def test_ignored_build_folder(self):
        self.assertEqual(self.snapshot(ignored='build\n'), ['new.py', 'src.py'])

    def test_unknown_build_folder_is_left_out(self):
        self.assertEqual(self.snapshot(), ['new.py', 'src.py'])

    def test_tracked_build_folder_is_source(self):
        self.assertEqual(self.snapshot(tracked=('build/make.sh',)), ['build/made.o', 'new.py', 'src.py'])


if __name__ == '__main__':
    unittest.main()
