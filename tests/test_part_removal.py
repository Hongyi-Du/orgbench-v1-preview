"""Which parts a test needs, from graded runs without one part (scripts/part_removal.py)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import part_removal  # noqa: E402


class FilesOfParts(unittest.TestCase):
    def test_a_shared_file_goes_with_its_largest_share(self):
        answer = {'files': {'a': {'1': 1}, 'b': {'1': 0.4, '2': 0.6}, 'c': {'2': 0.5, '3': 0.5}, 'd': {'0': 1}, 'e': {}}}
        self.assertEqual(part_removal.files_of_parts(answer, 3), {1: ['a'], 2: ['b', 'c'], 3: []})


class Measured(unittest.TestCase):
    def test_need_means_the_test_stops_passing(self):
        passed = {0: {'t1', 't2', 't3'}, 1: {'t2'}, 2: {'t1', 't3'}, 3: {'t2', 't3'}}
        got = part_removal.measured(passed, ['t1', 't2', 't3', 'flaky'], {'t1': [1, 3], 't2': [2], 't3': [1, 2]})
        self.assertEqual(got['needs'], {'t1': [1, 3], 't2': [2], 't3': [1]})
        self.assertEqual((got['tests'], got['cross_tests'], got['cross_reading']), (3, 0.333, 0.667))
        self.assertEqual(got['parts_needed'], {1: 2, 2: 1, 3: 1})
        self.assertEqual(got['same_parts_as_read'], 0.667)


class Statuses(unittest.TestCase):
    def test_reads_the_grader_report_and_survives_a_broken_build(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            self.assertEqual(part_removal.statuses(folder), (set(), set(), False))
            (folder / 'raw').mkdir()
            (folder / 'raw' / 'grader_report.json').write_text(json.dumps(
                {'f2p': {'PASSED': ['a'], 'FAILED': ['b'], 'ERROR': ['c'], 'SKIPPED': []}, 'p2p': {'PASSED': ['p']}}),
                encoding='utf-8')
            self.assertEqual(part_removal.statuses(folder), ({'a'}, {'a', 'b', 'c'}, True))


if __name__ == '__main__':
    unittest.main()
