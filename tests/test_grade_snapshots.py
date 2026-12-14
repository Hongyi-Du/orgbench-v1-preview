"""scripts/grade_snapshots.py: which snapshots get graded (offline; no Harbor run)."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'grade_snapshots.py'
HARBOR = importlib.util.find_spec('harbor') is not None


@unittest.skipUnless(HARBOR, 'the script imports orgbench_preview.harbor_io, which needs Harbor on this Python')
class PickTest(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('grade_snapshots', SCRIPT)
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)

    def test_nearest_to_each_mark_then_final(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ('000301', '000602', '000903', '001204', 'final'):
                (Path(folder) / ('%s.patch' % name)).write_bytes(b'')
            labels = [label for label, _ in self.module.pick(Path(folder), 600)]
            self.assertEqual(labels, ['602', '1204', 'final'])
            labels = [label for label, _ in self.module.pick(Path(folder), 300)]
            self.assertEqual(labels, ['301', '602', '903', '1204', 'final'])

    def test_only_final(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / 'final.patch').write_bytes(b'')
            self.assertEqual([label for label, _ in self.module.pick(Path(folder), 600)], ['final'])

    def test_patch_goes_into_the_task_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            toml, patch = Path(folder) / 'task.toml', Path(folder) / 'x.patch'
            toml.write_text('[environment]\nworkdir = "/app/rj-rust"\n', encoding='utf-8')
            self.assertEqual(self.module.patch_options(folder, patch),
                             {'patch': patch.resolve().as_posix(), 'workdir': '/app/rj-rust'})
            toml.write_text('[environment]\ncpus = 8\n', encoding='utf-8')
            self.assertEqual(self.module.patch_options(folder, patch), {'patch': patch.resolve().as_posix()})

    def test_an_unchanged_snapshot_is_not_graded_twice(self):
        with tempfile.TemporaryDirectory() as folder:
            patches = {}
            for name, content in (('601', b'a'), ('1202', b'b'), ('1802', b'b'), ('final', b'a')):
                patches[name] = Path(folder) / name
                patches[name].write_bytes(content)
            rows = [{'label': '601', 'reward': 0.1, 'exception': 'x'}, {'label': '1202', 'reward': 0.5, 'exception': None}]
            self.assertEqual(self.module.graded_before(rows, patches, patches['1802'])['label'], '1202')
            self.assertIsNone(self.module.graded_before(rows, patches, patches['final']))         # its twin failed


if __name__ == '__main__':
    unittest.main()
