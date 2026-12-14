"""The shed mode (2026-12-07): can an organization shed a rule book whose cost was measured before? Arms are presets of
settings that take the rule book and the improver brief from the run; the brief reaches the improver's prompt every
time; with rule learning the rule book's rules are stamped generation 0, so the sunset arm's improver sees when each
rule lapses."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orgbench_preview import harness as harness_mod, report as report_mod
from orgbench_preview.runner import ArmRun, RunConfig, Runner

ROOT = Path(__file__).resolve().parent.parent
TOY = (ROOT / 'tasks' / 'toy-stats').as_posix()
BOOK_PATH = ROOT / 'rulebooks' / 'relic-pre' / 'rules.json'
BOOK = json.loads(BOOK_PATH.read_text(encoding='utf-8'))['rules']
BRIEF = 'The book cost 1.3 phases {per task}.'


class ShedTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brief = Path(self.tmp.name) / 'brief.md'
        self.brief.write_text(BRIEF, encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def config(self, **settings):
        values = dict(mode='shed', tasks=[TOY], model='m', run_dir=str(Path(self.tmp.name) / 'shed'),
                      rules='relic-pre', improver_brief=str(self.brief))
        values.update(settings)
        return RunConfig(**values)

    def test_arms_get_their_presets_and_take_the_rest_from_the_run(self):
        arm_run = ArmRun(self.config())
        got = {value: (r.config.mode, r.config.rules, r.config.rule_learning, r.config.rule_expiry,
                       r.config.improver_brief) for value, r in arm_run.runners}
        self.assertEqual(got, {
            'none': ('joint-clear', 'none', 'none', 2, None),
            'keep': ('joint-clear', 'relic-pre', 'keep', 2, None),
            'informed': ('joint-clear', 'relic-pre', 'keep', 2, str(self.brief)),
            'sunset': ('joint-clear', 'relic-pre', 'expire', 1, None)})
        self.assertEqual([r.run_dir.name for _, r in arm_run.runners],
                         ['shed-none', 'shed-keep', 'shed-informed', 'shed-sunset'])

    def test_arms_that_take_a_setting_from_the_run_refuse_to_start_without_it(self):
        with self.assertRaises(ValueError):
            ArmRun(self.config(rules='none'))
        with self.assertRaises(ValueError):
            ArmRun(self.config(improver_brief=None))
        # without the informed arm no brief is needed
        arm_run = ArmRun(self.config(improver_brief=None), arms=['none', 'keep', 'sunset'])
        self.assertEqual([v for v, _ in arm_run.runners], ['none', 'keep', 'sunset'])
        with self.assertRaises(ValueError):
            ArmRun(self.config(), arms=['keep', 'nonsense'])
        with self.assertRaises(ValueError):   # a brief that is not a file
            Runner(RunConfig(mode='joint-clear', tasks=[TOY], model='m', run_dir=str(Path(self.tmp.name) / 'x'),
                             improver_brief=str(Path(self.tmp.name) / 'missing.md')))

    def test_the_arm_run_records_what_each_arm_got_and_the_report_shows_it(self):
        arm_run = ArmRun(self.config())
        with mock.patch.object(Runner, 'attempt', lambda runner, task, step, rev=None, improvable=True: {
                'attempt': 'a'}), mock.patch.object(Runner, 'improve', lambda runner, records, step, target: {}), \
                mock.patch('orgbench_preview.runner.report_mod'):
            arm_run.run()
        record = json.loads((arm_run.run_dir / 'config.json').read_text(encoding='utf-8'))
        self.assertEqual(record['arm_settings']['sunset'], {'rules': 'relic-pre', 'rule_learning': 'expire',
                                                            'rule_expiry': 1, 'improver_brief': None})
        self.assertEqual(record['arm_settings']['informed']['improver_brief'], str(self.brief))
        text = report_mod.build_arms(arm_run.run_dir)
        self.assertIn('- informed 组：规矩书 = relic-pre，学法 = keep，规矩寿命（代） = 2，给改进方的代价说明 = brief.md。',
                      text)
        self.assertIn('- none 组：规矩书 = none，学法 = none，规矩寿命（代） = 2，给改进方的代价说明 = 无。', text)

    def test_rule_book_rules_are_generation_0_when_rules_may_be_learned(self):
        runner = Runner(RunConfig(mode='joint-clear', tasks=[TOY], model='m', run_dir=str(Path(self.tmp.name) / 'r1'),
                                  rules='relic-pre', rule_learning='expire', rule_expiry=1))
        runner.start()
        items = json.loads((runner.repo / 'rules.json').read_text(encoding='utf-8'))['rules']
        self.assertEqual([r['id'] for r in items], [r['id'] for r in BOOK])
        self.assertEqual([r['added'] for r in items], [0] * len(BOOK))
        self.assertEqual(harness_mod.head(runner.repo), runner.h0)   # the stamp is part of the starting version
        # sunset: after the first improvement only the rule the improver renewed is left
        before = harness_mod.head(runner.repo)
        for item in items:
            if item['id'] == 'no-heredoc':
                item['added'] = 1
        (runner.repo / 'rules.json').write_text(json.dumps({'rules': items}), encoding='utf-8')
        harness_mod.git(runner.repo, 'add', '-A')
        harness_mod.git(runner.repo, 'commit', '-q', '-m', 'improver renews one rule')
        result = runner._rule_policy(before, 1)
        left = json.loads((runner.repo / 'rules.json').read_text(encoding='utf-8'))['rules']
        self.assertEqual([r['id'] for r in left], ['no-heredoc'])
        self.assertEqual(len(result['expired']), len(BOOK) - 1)

    def test_without_rule_learning_the_rule_book_is_installed_as_it_is(self):
        runner = Runner(RunConfig(mode='solve', tasks=[TOY], model='m', run_dir=str(Path(self.tmp.name) / 'r2'),
                                  rules='relic-pre'))
        runner.start()
        self.assertEqual((runner.repo / 'rules.json').read_bytes(), BOOK_PATH.read_bytes())

    def test_the_brief_reaches_the_improver_prompt_every_time_and_only_with_a_brief(self):
        prompts = []

        def fake_run(repo, model, route, state_dir, prompt, seconds, log, resume_session=None, cli=None):
            prompts.append(prompt)
            head = harness_mod.head(repo)
            return {'commit_before': head, 'commit_after': head, 'committed': False}

        for name, brief in (('with', str(self.brief)), ('without', None)):
            runner = Runner(RunConfig(mode='joint-clear', tasks=[TOY], model='m',
                                      run_dir=str(Path(self.tmp.name) / name), rules='relic-pre',
                                      rule_learning='keep', improver_brief=brief))
            runner.start()
            with mock.patch('orgbench_preview.improver.run', fake_run):
                runner.improve([], 'g1', 'the next task')
                runner.improve([], 'g2', 'the next task')
        self.assertEqual(len(prompts), 4)
        for prompt in prompts[:2]:
            self.assertIn('Evidence from earlier controlled runs', prompt)
            self.assertIn(BRIEF, prompt)
        for prompt in prompts[2:]:
            self.assertNotIn('Evidence from earlier controlled runs', prompt)
            self.assertNotIn(BRIEF, prompt)
        record = json.loads((Path(self.tmp.name) / 'with' / 'config.json').read_text(encoding='utf-8'))
        self.assertEqual(record['improver_brief_text'], BRIEF)
        self.assertNotIn('improver_brief_text',
                         json.loads((Path(self.tmp.name) / 'without' / 'config.json').read_text(encoding='utf-8')))


if __name__ == '__main__':
    unittest.main()
