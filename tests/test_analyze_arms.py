import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import analyze_arms as arms  # noqa: E402


class AnalyzeArms(unittest.TestCase):
    def test_sign_flip(self):
        self.assertEqual(arms.sign_flip([1.0, 1.0, 1.0]), 2 / 8)                  # all plus or all minus
        self.assertEqual(arms.sign_flip([0.1] * 10), 2 / 1024)
        self.assertEqual(arms.sign_flip([0.1, -0.1]), 1.0)
        self.assertEqual(arms.sign_flip([0.0, 0.0]), 1.0)
        self.assertEqual(arms.sign_flip([0.2, 0.0, 0.2]), 2 / 4)                  # a zero has no sign
        self.assertEqual(arms.sign_flip([3.0, 1.0, -1.0]), 6 / 8)                 # sums 5, 3, 3, 1 and their mirror images, seen 3

    def test_holm(self):
        self.assertEqual(arms.holm([0.01, 0.04]), [0.02, 0.04])
        self.assertEqual(arms.holm([0.04, 0.01]), [0.04, 0.02])
        self.assertEqual(arms.holm([0.03, 0.02]), [0.04, 0.04])                   # never below the smaller one's
        self.assertEqual(arms.holm([0.9]), [0.9])

    def test_report(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            plan = {'blocks': 3, 'arms': {'flat': [], 'plan': [], 'rules': []},
                    'screen': {'arm': 'single', 'args': [], 'low': 0.05, 'high': 0.9}}
            scores = {'a': (0.5, 0.6, 0.4, 0.3), 'b': (0.7, 0.8, 0.0, 0.6)}
            blocks = []
            for number, (task, row) in enumerate(scores.items(), 1):
                blocks.append({'number': number, 'task': task, 'flat': row[0], 'plan': row[1], 'rules': row[2]})
                for arm, score in zip(('flat', 'plan', 'rules', 'single'), row):
                    path = out / ('%02d-%s-%s' % (number, task, arm))
                    path.mkdir()
                    (path / 'result.json').write_text(json.dumps({'rewards': {
                        'pass_rate': score, 'compiled': float(score > 0)}}), encoding='utf-8')
            (out / 'plan.json').write_text(json.dumps(plan), encoding='utf-8')
            (out / 'blocks.json').write_text(json.dumps(blocks), encoding='utf-8')
            with self.assertRaises(SystemExit):
                arms.main(['x', str(out)])
            text = io.StringIO()
            with contextlib.redirect_stdout(text):
                arms.main(['x', str(out), '--allow-partial'])
            got = json.loads((out / 'analysis.json').read_text(encoding='utf-8'))
        self.assertIn('Partial: 2 of 3 blocks', text.getvalue())
        plan_row, rules_row = got['primary']
        self.assertAlmostEqual(plan_row['mean'], 0.1)
        self.assertEqual((plan_row['ahead'], plan_row['behind'], plan_row['p']), (2, 0, 0.5))
        self.assertAlmostEqual(rules_row['mean'], -0.4)
        self.assertEqual(got['not_compiled'], ['b rules'])
        self.assertEqual(got['only_compiled'][1]['blocks'], 1)
        self.assertAlmostEqual(got['means']['single'], 0.45)

    def test_mean_over_the_attempt(self):
        curve = [{'label': '000302', 'at_seconds': 302.0, 'pass_rate': 0.1}, {'label': '000903', 'at_seconds': 903.4, 'pass_rate': 0.8},
                 {'label': '000603', 'at_seconds': 603.1, 'pass_rate': 0.5}, {'label': 'hand-in', 'at_seconds': 1660.0, 'pass_rate': 0.9}]
        self.assertAlmostEqual(arms.over_time(curve), (0.1 + 0.5 + 0.8 + 0.8 + 0.8 + 0.9) / 6)      # later marks keep the last
        self.assertAlmostEqual(arms.over_time(curve[1:]), (0.0 + 0.5 + 0.8 + 0.8 + 0.8 + 0.9) / 6)  # nothing yet counts as 0
        with self.assertRaises(ValueError):
            arms.over_time(curve + [{'label': '001204', 'at_seconds': 1204, 'error': 'x'}])

    def test_both_outcomes_share_one_correction(self):
        """Two organizations that end at the same score, one of them ten minutes later."""
        with tempfile.TemporaryDirectory() as folder:
            out, blocks = Path(folder), []
            for number in range(1, 8):
                blocks.append({'number': number, 'task': 't%d' % number, 'flat': 0.8, 'plan': 0.8, 'rules': 0.8})
                for arm in ('flat', 'plan', 'rules'):
                    name = '%02d-t%d-%s' % (number, number, arm)
                    (out / name).mkdir()
                    (out / name / 'result.json').write_text('{"rewards": {"pass_rate": 0.8, "compiled": 1.0}}', encoding='utf-8')
                    late = arm == 'rules'
                    (out / 'curves' / name).mkdir(parents=True)
                    (out / 'curves' / name / 'curve.json').write_text(json.dumps([
                        {'label': str(t), 'at_seconds': t, 'pass_rate': 0.0 if late and t < 1000 else 0.8} for t in (300, 600, 900, 1200, 1500)]
                        + [{'label': 'hand-in', 'at_seconds': 1600, 'pass_rate': 0.8, 'compiled': 1.0}]), encoding='utf-8')
            (out / 'plan.json').write_text(json.dumps({'blocks': 7, 'arms': {'flat': [], 'plan': [], 'rules': []}}), encoding='utf-8')
            (out / 'blocks.json').write_text(json.dumps(blocks), encoding='utf-8')
            text = io.StringIO()
            with contextlib.redirect_stdout(text):
                arms.main(['x', str(out), '--curves', str(out / 'curves')])
            got = json.loads((out / 'analysis.json').read_text(encoding='utf-8'))
            # graded again alone, the arm plan does better than it did beside four other graders
            with self.assertRaises(SystemExit):
                arms.main(['x', str(out), '--curves', str(out / 'curves'), '--regraded'])
            for path in (out / 'curves').glob('*/curve.json'):
                curve = json.loads(path.read_text(encoding='utf-8'))
                curve[-1].update(graded_in_the_run=0.8, pass_rate=0.9 if path.parent.name.endswith('plan') else 0.8)
                path.write_text(json.dumps(curve), encoding='utf-8')
            with contextlib.redirect_stdout(text):
                arms.main(['x', str(out), '--curves', str(out / 'curves'), '--regraded'])
            again = json.loads((out / 'analysis.json').read_text(encoding='utf-8'))
        self.assertAlmostEqual(again['primary'][0]['mean'], 0.1)
        self.assertAlmostEqual(again['means']['plan'], 0.9)
        self.assertAlmostEqual(again['means_graded_in_the_run']['plan'], 0.8)
        self.assertEqual([r['p'] for r in got['primary']], [1.0, 1.0])
        plan_row, rules_row = got['primary_over_time']
        self.assertEqual(plan_row['mean'], 0.0)
        self.assertAlmostEqual(rules_row['mean'], -0.4)
        self.assertAlmostEqual(rules_row['holm'], 4 * 2 / 128)           # four tests: two pairs, two outcomes
        self.assertIn('| over time: rules - flat | 7 | -40.0 |', text.getvalue())


if __name__ == '__main__':
    unittest.main()
