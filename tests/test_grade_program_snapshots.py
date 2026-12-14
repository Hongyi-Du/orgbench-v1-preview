import io
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import grade_program_snapshots as snapshots  # noqa: E402


def bash():
    """Git's own bash on Windows (a plain `bash` there can be WSL's), else the one on PATH."""
    if sys.platform != 'win32':
        return shutil.which('bash')
    at = Path(shutil.which('git') or 'git').resolve()
    return next((str(p / 'bin' / 'bash.exe') for p in at.parents if (p / 'bin' / 'bash.exe').exists()), None)


class GradeProgramSnapshots(unittest.TestCase):
    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.repo), '-c', 'user.name=t', '-c', 'user.email=t@example.org']
                              + list(args), capture_output=True, check=True).stdout

    @unittest.skipUnless(bash(), 'needs bash')
    def test_a_snapshot_that_holds_the_members_executable(self):
        with tempfile.TemporaryDirectory() as folder:
            self.repo, patch = Path(folder) / 'repo', Path(folder) / 'one.patch'
            self.repo.mkdir()
            self.git('init', '-q')
            self.git('config', 'core.autocrlf', 'false')
            (self.repo / 'README.md').write_bytes(b'docs\n')
            self.git('add', 'README.md')
            self.git('commit', '-q', '-m', 'start')
            (self.repo / 'executable').write_bytes(b'\x7fELF mine\x00')
            (self.repo / 'compile.sh').write_bytes(b'cc main.c -o executable\n')
            self.git('add', '-A')
            patch.write_bytes(self.git('diff', '--cached', '--binary', 'HEAD'))
            self.git('reset', '-q', '--hard')
            (self.repo / 'executable').write_bytes(b'\x7fELF the reference\x00')       # untracked, as in the image

            plain = subprocess.run(['git', '-C', str(self.repo), 'apply', '--binary', str(patch)], capture_output=True)
            self.assertIn(b'already exists', plain.stderr)
            done = subprocess.run([bash(), '-c', snapshots.apply_script(patch.as_posix(), self.repo.as_posix())],
                                  capture_output=True)
            self.assertEqual((done.returncode, done.stderr), (0, b''))
            self.assertEqual((self.repo / 'compile.sh').read_bytes(), b'cc main.c -o executable\n')
            self.assertEqual((self.repo / 'executable').read_bytes(), b'\x7fELF mine\x00')

    def test_snapshots_in_time_order_without_the_failed_and_the_final_one(self):
        with tempfile.TemporaryDirectory() as folder:
            run, trial = Path(folder) / 'run', Path(folder) / 'trial'
            (trial / 'agent').mkdir(parents=True)
            run.mkdir()
            with tarfile.open(trial / 'agent' / 'snapshots.tgz', 'w:gz') as tar:
                for name in ('001200', '000600', '001800', 'final'):
                    info = tarfile.TarInfo('./%s.patch' % name)
                    info.size = len(name)
                    tar.addfile(info, io.BytesIO(name.encode()))
            rows = [{'label': '001200', 'at_seconds': 1200.0, 'exit': 0}, {'label': '000600', 'at_seconds': 600.0, 'exit': 0},
                    {'label': '001800', 'at_seconds': 1800.0, 'exit': 1}, {'label': 'final', 'at_seconds': 2000.0, 'exit': 0}]
            (run / 'attempts.jsonl').write_text(json.dumps({'trial_dir': str(trial), 'snapshots': rows}) + '\n', encoding='utf-8')
            found, _ = snapshots.snapshots_of(run)
        self.assertEqual(list(found.items()), [('000600', (600.0, b'000600')), ('001200', (1200.0, b'001200'))])


if __name__ == '__main__':
    unittest.main()
