"""A route that refuses requests outright (HTTP 401/403) stops the attempt and the run. 2026-11-27: from 12:49Z the
user-settings route answered '403 预扣费额度失败' (its account's balance was below one request's pre-charge); the CLI
retried each launch ten times, every member used up its error relaunches, and then the next arm did the same.
Offline: no Harbor run, no model call."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from orgbench_preview.members import route_error, route_refused
from orgbench_preview.runner import ArmRun, RouteRefused, RunConfig

HARBOR = importlib.util.find_spec('harbor') is not None

ROOT = Path(__file__).resolve().parent.parent
TOY = (ROOT / 'tasks' / 'toy-stats').as_posix()
REFUSED = {'is_error': True, 'terminal_reason': 'api_error', 'subtype': 'success',
           'result': 'Failed to authenticate. API Error: 403 预扣费额度失败, 当前可支配额度: ＄2.540770, '
                     '折后需要预扣费额度: ＄3.391574 (request id: 20261127131942)'}


class RouteRefusedTest(unittest.TestCase):
    def test_refusals_are_told_apart_from_outages(self):
        self.assertTrue(route_refused(REFUSED))
        self.assertTrue(route_refused(dict(REFUSED, result='API Error: 401 authentication_error')))
        self.assertFalse(route_error(REFUSED))           # not a 5xx: no wait-and-resume
        outage = dict(REFUSED, result='API Error: 503 上游服务暂时不可用，请稍后重试')
        self.assertFalse(route_refused(outage))
        self.assertTrue(route_error(outage))             # 5xx keeps its meaning: wait, then resume
        self.assertFalse(route_refused(dict(REFUSED, result='API Error: 400 invalid_request_error')))
        self.assertFalse(route_refused(dict(REFUSED, result='API Error: 4030 not a status')))
        self.assertFalse(route_refused(dict(REFUSED, is_error=False)))
        self.assertFalse(route_refused(dict(REFUSED, terminal_reason='blocking_limit')))
        self.assertFalse(route_refused(None))

    def test_a_refused_attempt_stops_the_run(self):
        with tempfile.TemporaryDirectory() as folder:
            config = RunConfig(mode='done-owner', tasks=[TOY], model='m', run_dir=str(Path(folder) / 'run'))
            arm_run = ArmRun(config)
            called = []

            def refused(task, step, rev=None, improvable=True):
                called.append(arm_run.runners[0][0])
                raise RouteRefused({'attempt': 'a000', 'task': 'toy-stats',
                                    'route_refused': {'member': 'r1', 'text': REFUSED['result']}})

            def next_arm(task, step, rev=None, improvable=True):
                called.append(arm_run.runners[1][0])
                return {}

            arm_run.runners[0][1].attempt = refused
            arm_run.runners[1][1].attempt = next_arm
            with self.assertRaises(RouteRefused):
                arm_run.run()
            self.assertEqual(called, ['none'])            # the arm after the refusal never started
            stopped = json.loads((Path(folder) / 'run' / 'stopped.json').read_text(encoding='utf-8'))
            self.assertEqual((stopped['why'], stopped['attempt']), ('route_refused', 'a000'))
            self.assertIn('403', stopped['route_refused']['text'])

    def test_the_reports_mark_the_refused_attempt_void(self):
        """runs/refused-dry-2's report showed the refused attempt as score 0.000 and said nothing about the stop."""
        from orgbench_preview import report
        refused = {'attempt': 'a000', 'step': 'solve-toy-stats-0', 'task': 'toy-stats', 'harness_commit': 'abcdef0',
                   'reward': 0.0, 'seconds': 3.8, 'route_refused': {'member': 'r1', 'text': REFUSED['result']}}
        stop = {'why': 'route_refused', 'attempt': 'a000', 'route_refused': refused['route_refused']}
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder) / 'run'
            arm_dirs = {'none': run / 'arms' / 'done-owner-none', 'first': run / 'arms' / 'done-owner-first'}
            for path in arm_dirs.values():
                path.mkdir(parents=True)
            (run / 'config.json').write_text(json.dumps({
                'mode': 'done-owner', 'base': 'solve', 'vary': 'done_owner', 'arms': ['none', 'first'],
                'arm_dirs': {k: v.as_posix() for k, v in arm_dirs.items()}, 'tasks': [TOY], 'model': 'm'}),
                encoding='utf-8')
            (arm_dirs['none'] / 'attempts.jsonl').write_text(json.dumps(refused, ensure_ascii=False) + '\n',
                                                              encoding='utf-8')
            (run / 'stopped.json').write_text(json.dumps(stop, ensure_ascii=False), encoding='utf-8')
            text = report.build_arms(run)
            self.assertIn('| none | %s | — |' % report.VOID_TEXT, text)     # no score, no average
            self.assertIn('| first | 没开（运行已停） |', text)
            self.assertIn('运行停在尝试 a000', text)
            # the arm's own report (a plain run folder) says the same
            (arm_dirs['none'] / 'config.json').write_text(json.dumps({'mode': 'solve', 'model': 'm'}),
                                                          encoding='utf-8')
            (arm_dirs['none'] / 'stopped.json').write_text(json.dumps(stop, ensure_ascii=False), encoding='utf-8')
            single = report.build(arm_dirs['none'])
            self.assertIn('| %s |' % report.VOID_TEXT, single)
            self.assertIn('运行停在尝试 a000', single)

    @unittest.skipUnless(HARBOR, 'needs Harbor (the agent module imports it)')
    def test_the_agent_hands_the_refusal_to_the_runner(self):
        """The offline end-to-end check of 2026-11-27 (runs/refused-dry-1): the agent stopped both members and wrote
        route_refused into orgagent.json, but its Harbor metadata left the key out, so the runner never saw it and
        started the next arm. The same list left out member_records, so every attempt's `relaunches` was empty."""
        from orgbench_preview.agents.org import RUNNER_KEYS
        for key in ('route_refused', 'member_records', 'member_compact', 'done', 'snapshots'):
            self.assertIn(key, RUNNER_KEYS)


if __name__ == '__main__':
    unittest.main()
