"""The fixed rule that decides which tasks suit an organization."""
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('select_org_tasks', ROOT / 'scripts' / 'select_org_tasks.py')
select = importlib.util.module_from_spec(spec)
spec.loader.exec_module(select)


def row(**change):
    return dict({'code_lines': 2000, 'largest_part': 0.4, 'parts_with_code': 4, 'parts_with_tests': 4,
                 'shared_lines': 0.1, 'cross_tests': 0.5}, **change)


class RuleTests(unittest.TestCase):
    def test_conditions(self):
        self.assertEqual(select.verdict(row()), [])
        self.assertEqual(select.verdict(row(code_lines=999)), ['size'])
        self.assertEqual(select.verdict(row(largest_part=0.61)), ['balance'])
        self.assertEqual(select.verdict(row(parts_with_code=2)), ['balance'])
        self.assertEqual(select.verdict(row(parts_with_tests=2)), ['measured'])
        self.assertEqual(select.verdict(row(cross_tests=0.19, shared_lines=0.19)), ['cooperation'])
        self.assertEqual(select.verdict(row(cross_tests=0.0, shared_lines=0.2)), [])

    def test_conditions_for_a_program_to_rebuild(self):
        program = {'largest_part': 0.23, 'parts_with_tests': 7, 'cross_tests': 1.0, 'outside_the_list': 0.0}
        self.assertEqual(select.verdict(program), [])
        for change, failed in (({'largest_part': 0.61}, 'balance'), ({'parts_with_tests': 2}, 'balance'),
                               ({'outside_the_list': 0.11}, 'measured'), ({'cross_tests': 0.19}, 'cooperation')):
            self.assertEqual(select.verdict(dict(program, **change)), [failed])

    def test_two_readings_must_agree_or_a_third_decides(self):
        good, bad = row(), row(largest_part=0.9)
        self.assertEqual(select.decide([good, good]), (True, [], False))
        self.assertEqual(select.decide([bad, bad]), (False, ['balance'], False))
        self.assertEqual(select.decide([good, bad]), (None, ['balance'], True))
        self.assertEqual(select.decide([good, bad, good]), (True, [], False))
        self.assertEqual(select.decide([good, bad, bad]), (False, ['balance'], False))
        self.assertTrue(select.decide([good])[2])


if __name__ == '__main__':
    unittest.main()
