import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import run_plan  # noqa: E402

USAGE = ('Gemini Models\tWeekly Limit Remaining\t37%\t2026-12-12T22:17:34Z\n'
         'Gemini Models\tFive Hour Limit Remaining\tdisabled\t\n'
         'Claude and GPT models\tWeekly Limit Remaining\t100%\t1970-01-01T00:00:00Z\n'
         'Claude and GPT models\tFive Hour Limit Remaining\t44%\t2026-12-13T00:26:25Z\n')


class Stub(run_plan.Plan):
    """A plan whose attempts are looked up instead of run: scores[(task, arm)], or 'cut' for a refused route."""

    def __init__(self, out, scores, left=None, window=None):
        super().__init__(out)
        self.scores, self.left, self.launched, self.together = scores, left or [], [], []
        self.window = window or []                  # what the five-hour limit says, one entry per reading
        self.now, self.lock = 0, threading.Lock()

    def git(self, *args):
        return 0, ''

    def pull(self, task):
        return None

    def quota(self, kind='weekly'):
        if kind == 'five hour':
            return self.window.pop(0) if self.window else 100.0
        return self.left.pop(0) if self.left else 100.0

    def wait_for_window(self, name, every=0):
        super().wait_for_window(name, 0)

    def launch(self, task, folder, extra):
        folder.mkdir()
        with self.lock:
            self.launched.append((task, folder.name.rsplit('-', 1)[1], tuple(extra)))
            self.now += 1
            self.together.append(self.now)
        time.sleep(0.05)
        with self.lock:
            self.now -= 1
        score = self.scores[task, folder.name.rsplit('-', 1)[1]]
        refused = {'text': '429'} if score == 'cut' else None
        return {'task': task, 'rewards': {'pass_rate': 0.0 if refused else score, 'compiled': 1.0}, 'seconds': 1.0,
                'exception': None, 'route_refused': refused}


class RunPlan(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.out = Path(self.folder.name)
        self.addCleanup(self.folder.cleanup)

    def plan(self, **changes):
        plan = {'preview': 'x', 'preview_commit': 'abcdef0', 'common_args': [], 'task_dir': str(self.out),
                'arms': {'flat': ['--members', '3'], 'rules': ['--rules', 'relic-pre']}, 'blocks': 2,
                'tasks': ['t1', 't2', 't3', 't4'],
                'screen': {'arm': 'single', 'args': ['--members', '1'], 'low': 0.05, 'high': 0.9},
                'quota': {'row': 'Gemini Models', 'reserve': 25}, **changes}
        (self.out / 'plan.json').write_text(json.dumps(plan), encoding='utf-8')

    def test_quota_text(self):
        self.assertEqual(run_plan.limit_left(USAGE), 37.0)
        self.assertEqual(run_plan.limit_left(USAGE, 'Claude and GPT models'), 100.0)
        self.assertEqual(run_plan.limit_left(USAGE, 'Claude and GPT models', 'five hour'), 44.0)
        self.assertEqual(run_plan.limit_left(USAGE, kind='five hour'), 100.0)         # switched off: nothing to wait for
        self.assertIsNone(run_plan.limit_left('agy: not signed in\n'))

    def test_a_block_waits_for_the_next_five_hour_window(self):
        """2026-12-12 22:30Z: the five-hour limit was back, about five blocks large; one that runs out in the middle of a
        block cuts all its arms."""
        self.plan(screen=None, tasks=['t1', 't2'], quota={'row': 'Gemini Models', 'reserve': 25, 'five_hour': 35})
        scores = {(t, a): 0.5 for t in ('t1', 't2') for a in ('flat', 'rules')}
        run = Stub(self.out, scores, window=[60.0, 20.0, None, 20.0, 100.0])
        self.assertEqual(run.run(), 0)
        self.assertEqual((run.window, len(run.launched)), ([], 4))
        log = (self.out / 'run.log').read_text(encoding='utf-8')
        self.assertEqual(log.count('waits: 20.0 % of the five-hour limit left, a start needs 35 %'), 1)
        unread = Stub(self.out, scores, window=[None] * 5)
        unread.plan = json.loads((self.out / 'plan.json').read_text(encoding='utf-8'))
        unread.wait_for_window('block t3')
        self.assertEqual(unread.window, [])

    def test_only_tasks_that_leave_room_get_a_block(self):
        self.plan()
        scores = {('t1', 'single'): 0.97, ('t2', 'single'): 0.5, ('t3', 'single'): 0.6, ('t4', 'single'): 0.7,
                  ('t2', 'flat'): 0.6, ('t2', 'rules'): 0.4, ('t3', 'flat'): 0.7, ('t3', 'rules'): 0.65}
        run = Stub(self.out, scores)
        self.assertEqual(run.run(), 0)
        blocks = json.loads((self.out / 'blocks.json').read_text(encoding='utf-8'))
        self.assertEqual(blocks, [{'number': 2, 'task': 't2', 'flat': 0.6, 'rules': 0.4, 'minutes_apart': 0.0},
                                  {'number': 3, 'task': 't3', 'flat': 0.7, 'rules': 0.65, 'minutes_apart': 0.0}])
        self.assertNotIn(('t4', 'single', ('--members', '1')), run.launched)       # two blocks are enough
        self.assertGreaterEqual(max(run.together), 2)                              # the arms of a block run together

        again = Stub(self.out, {})
        self.assertEqual((again.run(), again.launched), (0, []))                   # everything is read from disk

    def test_below_the_reserve_nothing_new_starts(self):
        self.plan(tasks=['t2'], blocks=1)
        run = Stub(self.out, {('t2', 'single'): 0.5}, left=[60.0, 24.0])
        self.assertEqual(run.run(), run_plan.PAUSED)
        self.assertEqual(run.launched, [('t2', 'single', ('--members', '1'))])
        later = Stub(self.out, {('t2', 'flat'): 0.6, ('t2', 'rules'): 0.4})
        self.assertEqual(later.run(), 0)
        self.assertEqual(sorted(x[1] for x in later.launched), ['flat', 'rules'])

    def test_a_block_starts_whole(self):
        """The quota is read once for a block: it may not fall below the reserve between two of its arms."""
        self.plan(tasks=['t2'], blocks=1, screen=None)
        run = Stub(self.out, {('t2', 'flat'): 0.6, ('t2', 'rules'): 0.4}, left=[25.0, 24.0, 24.0])
        self.assertEqual(run.run(), 0)
        self.assertEqual(len(run.launched), 2)

    def test_an_attempt_the_route_cut_is_void_and_runs_again(self):
        self.plan(tasks=['t2'], blocks=1, screen=None)
        run = Stub(self.out, {('t2', 'flat'): 0.6, ('t2', 'rules'): 'cut'})
        self.assertEqual(run.run(), run_plan.REFUSED)
        self.assertTrue((self.out / '01-t2-rules.void-1').exists())
        self.assertFalse((self.out / 'blocks.json').exists())
        later = Stub(self.out, {('t2', 'rules'): 0.3})
        self.assertEqual(later.run(), 0)
        self.assertEqual(later.launched, [('t2', 'rules', ('--rules', 'relic-pre'))])

    def test_tasks_of_the_intake(self):
        order, state, ported = self.out / 'order.json', self.out / 'state.json', self.out / 'ported'
        ported.mkdir()
        for name in ('a', 'd'):
            (self.out / name).mkdir()
        order.write_text(json.dumps({'order': ['x/a', 'x/b', 'x/c', 'x/d', 'x/e']}), encoding='utf-8')
        state.write_text(json.dumps({
            'a': {'instance': 'x/a', 'admitted': True, 'suits': True, 'why': '', 'parts': '5 parts'},
            'b': {'instance': 'x/b', 'admitted': False, 'suits': None, 'why': 'passes 60 %', 'parts': ''},
            'd': {'instance': 'x/d', 'admitted': True, 'suits': True, 'why': '', 'parts': '6 parts'}}), encoding='utf-8')
        (ported / 'ported.jsonl').write_text(json.dumps({'ported_from': 'x/c', 'error': 'no image'}) + '\n', encoding='utf-8')
        plan = json.loads(json.dumps({'intake': {'order': str(order), 'state': str(state), 'ported': str(ported),
                                                 'parts': '', 'skip': ['a']}, 'task_dir': str(self.out)}))
        run = Stub(self.out, {})
        run.plan = plan
        feed = run.tasks()
        self.assertEqual(next(feed), (4, 'd'))
        run.stop = run_plan.PAUSED                   # x/e is not decided: a stopped run does not wait for it
        self.assertEqual(list(feed), [])


if __name__ == '__main__':
    unittest.main()
