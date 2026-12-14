"""Runner side of the bureaucracy modes, without Harbor: installing a rule book, and what each rule-learning style does
to the rules.json an improver committed (none: undone; keep: new rules stamped; expire: old rules deleted)."""
import json
import tempfile
import unittest
from pathlib import Path

from orgbench_preview import harness as harness_mod, modes
from orgbench_preview.runner import ArmRun, RunConfig, Runner

ROOT = Path(__file__).resolve().parent.parent
TOY = (ROOT / 'tasks' / 'toy-stats').as_posix()


def rule(rule_id, **extra):
    return dict({'id': rule_id, 'kind': 'guidance', 'text': 'rule %s' % rule_id}, **extra)


class RuleLearningTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def runner(self, **settings) -> Runner:
        config = RunConfig(mode=settings.pop('mode', 'joint-clear'), tasks=[TOY], model='m',
                           run_dir=str(Path(self.tmp.name) / 'run'), **settings)
        runner = Runner(config)
        runner.start()
        return runner

    def commit_rules(self, runner, items, message='improver'):
        (runner.repo / 'rules.json').write_text(json.dumps({'rules': items}), encoding='utf-8')
        harness_mod.git(runner.repo, 'add', '-A')
        harness_mod.git(runner.repo, 'commit', '-q', '-m', message)

    def rules_now(self, runner):
        path = runner.repo / 'rules.json'
        return json.loads(path.read_text(encoding='utf-8'))['rules'] if path.exists() else None

    def test_rule_book_is_part_of_h0(self):
        runner = self.runner(mode='solve', rules='relic-post')
        self.assertTrue((runner.repo / 'rules.json').exists())
        self.assertIn('rule book relic-post', harness_mod.git(runner.repo, 'log', '-1', '--format=%s'))
        tools = self.runner_with_tools()
        self.assertTrue((tools.repo / 'tools' / 'heavy.sh').exists())

    def runner_with_tools(self):
        config = RunConfig(mode='solve', tasks=[TOY], model='m', run_dir=str(Path(self.tmp.name) / 'run2'),
                           rules='tools-first')
        runner = Runner(config)
        runner.start()
        return runner

    def test_none_undoes_the_improvers_rules(self):
        runner = self.runner(rule_learning='none')
        before = harness_mod.head(runner.repo)
        self.commit_rules(runner, [rule('a')])
        result = runner._rule_policy(before, 1)
        self.assertIsNone(self.rules_now(runner))
        self.assertEqual(result['actions'], ["reverted the improver's changes to rules.json"])

    def test_keep_stamps_new_rules(self):
        runner = self.runner(rule_learning='keep')
        before = harness_mod.head(runner.repo)
        self.commit_rules(runner, [rule('a'), rule('b', added=0)])
        result = runner._rule_policy(before, 1)
        self.assertEqual([r['added'] for r in self.rules_now(runner)], [1, 1])
        self.assertEqual(result['new_ids'], ['a', 'b'])
        self.assertEqual(result['after']['rules'], 2)

    def test_expire_deletes_rules_past_their_life_unless_renewed(self):
        runner = self.runner(rule_learning='expire', rule_expiry=2, rules='relic-post')
        before = harness_mod.head(runner.repo)
        # generation 1: the preset rules (added 0) still live; a new rule is stamped 1
        self.commit_rules(runner, json.loads((ROOT / 'rulebooks' / 'relic-post' / 'rules.json').read_text(
            encoding='utf-8'))['rules'] + [rule('new')])
        result = runner._rule_policy(before, 1)
        self.assertEqual(result['expired'], [])
        # generation 2: the preset rules die except one the improver renewed; 'new' (added 1) lives on
        before = harness_mod.head(runner.repo)
        items = self.rules_now(runner)
        for item in items:
            if item['id'] == 'act':
                item['added'] = 2
        self.commit_rules(runner, items)
        result = runner._rule_policy(before, 2)
        self.assertEqual(sorted(r['id'] for r in self.rules_now(runner)), ['act', 'new'])
        self.assertEqual(len(result['expired']), 8)

    def test_solve_refuses_rule_learning(self):
        with self.assertRaises(ValueError):
            Runner(RunConfig(mode='solve', tasks=[TOY], model='m', run_dir=str(Path(self.tmp.name) / 'x'),
                             rule_learning='keep'))

    def test_stream_arms_alternate_task_by_task(self):
        # Until 2026-12-03 rule-learning ran one arm's whole stream after the other, hours apart; levels hours apart
        # are not comparable (2026-12-01), so each task's step (attempt, then improvement) now runs for every arm
        # before the next task, with the arm order rotated by task.
        from unittest import mock
        tasks = [TOY, (ROOT / 'tasks' / 'toy-text').as_posix(), TOY]
        config = RunConfig(mode='rule-learning', tasks=tasks, model='m', run_dir=str(Path(self.tmp.name) / 'rl'))
        arm_run = ArmRun(config)
        calls = []

        def attempt(runner, task, step, rev=None, improvable=True):
            calls.append(('attempt', runner.config.rule_learning, step))
            return {'attempt': 'a%d' % len(calls)}

        def improve(runner, records, step, target):
            calls.append(('improve', runner.config.rule_learning, step))
            return {}

        with mock.patch.object(Runner, 'attempt', attempt), mock.patch.object(Runner, 'improve', improve), \
                mock.patch('orgbench_preview.runner.report_mod'):
            arm_run.run()
        arms = modes.ARM_MODES['rule-learning']['arms']   # none, keep, expire, tools-first
        expected = []
        for i in range(3):
            order = arms[i:] + arms[:i]
            for arm in order:
                expected.append(('attempt', arm, 't%d-%s-0' % (i, Path(tasks[i]).name)))
                if i < 2:   # no improvement after the last task (improve_last is off)
                    expected.append(('improve', arm, 'after-a%d' % len(expected)))
        self.assertEqual([c[:2] for c in calls], [e[:2] for e in expected])
        self.assertEqual([c[2] for c in calls if c[0] == 'attempt'], [e[2] for e in expected if e[0] == 'attempt'])
        for _, runner in arm_run.runners:   # every arm's harness was set up once, before its first attempt
            self.assertTrue((runner.run_dir / 'config.json').exists())

    def test_arm_run_builds_one_runner_per_arm(self):
        config = RunConfig(mode='owner-wait', tasks=[TOY], model='m', run_dir=str(Path(self.tmp.name) / 'arms'))
        arm_run = ArmRun(config)
        self.assertEqual([v for v, _ in arm_run.runners], modes.ARM_MODES['owner-wait']['arms'])
        for value, runner in arm_run.runners:
            self.assertEqual((runner.config.mode, runner.config.rules, runner.config.owner_delay),
                             ('solve', 'owner-gates', value))
            self.assertTrue(runner.run_dir.as_posix().endswith('owner-delay-%s' % value))


if __name__ == '__main__':
    unittest.main()
