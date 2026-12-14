"""orgbench_preview.rules: rule book checks, the decisions of the rule engine, and the shipped rule books."""
import json
import unittest
from pathlib import Path

from orgbench_preview import rules as rules_mod
from orgbench_preview.rules import RuleEngine

ROOT = Path(__file__).resolve().parent.parent
BOOKS = ROOT / 'rulebooks'
HEAVY = json.loads((BOOKS / 'relic-pre' / 'rules.json').read_text(encoding='utf-8'))['rules'][-2]['match']


class Clock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now


def book(*items):
    rules, errors = rules_mod.load(json.dumps({'rules': list(items)}))
    assert not errors, errors
    return rules


class LoadTest(unittest.TestCase):
    def test_empty_means_no_rules(self):
        self.assertEqual(rules_mod.load(''), ([], []))

    def test_bad_rules_are_dropped_with_a_reason(self):
        rules, errors = rules_mod.load(json.dumps({'rules': [
            {'id': 'ok', 'text': 'fine'},
            {'id': 'ok', 'text': 'duplicate id'},
            {'id': 'bad kind', 'text': 'x'},
            {'id': 'x1', 'kind': 'deny', 'text': 'no pattern'},
            {'id': 'x2', 'kind': 'deny', 'text': 'bad pattern', 'match': '('},
            {'id': 'x3', 'kind': 'approval', 'text': 't', 'match': 'a', 'approver': 'boss'},
        ]}))
        self.assertEqual([r['id'] for r in rules], ['ok'])
        self.assertEqual(len(errors), 5)

    def test_shipped_books_load_cleanly(self):
        for folder in sorted(p for p in BOOKS.iterdir() if p.is_dir()):
            rules, errors = rules_mod.load_folder(folder)
            self.assertEqual(errors, [], folder.name)
            self.assertTrue(rules, folder.name)
        pre = rules_mod.counts(rules_mod.load_folder(BOOKS / 'relic-pre')[0])
        post = rules_mod.counts(rules_mod.load_folder(BOOKS / 'relic-post')[0])
        self.assertGreater(pre['rules'], 2 * post['rules'])
        self.assertGreater(pre['strong'], post['strong'])

    def test_render_lists_rules_and_explains_approvals(self):
        text = rules_mod.render(book({'id': 'g', 'text': 'Be kind.'},
                                     {'id': 'a', 'kind': 'approval', 'text': 'Ask first.', 'match': 'pytest'}),
                                review_tools=True)
        self.assertIn('- g: Be kind.', text)
        self.assertIn('a (enforced: needs approval by another member): Ask first.', text)
        self.assertIn('`approve`', text)
        self.assertEqual(rules_mod.render([]), '')


class HeavyPatternTest(unittest.TestCase):
    def test_builds_and_test_runs_match(self):
        for command in ('pytest -q', 'cd /app && python -m pytest test/ -x', 'python3 -m pytest',
                        'cmake --build build -j2', 'make -j4', '(cd build && ctest --output-on-failure)',
                        'timeout 900 python -m pytest', 'PYTHONPATH=. pytest tests', 'ninja -C build'):
            self.assertRegex(command, HEAVY, command)

    def test_compilers_and_other_languages_match(self):
        # first ladder pilot (2026-12-01): Haiku members on Glaze compiled only
        # with g++ behind `timeout N` / `cd /app &&` / `date -u &&`, so the old pattern (pytest, ctest, make, ninja,
        # cmake --build) never fired and no build approval was ever asked. The formal task set also has Go, Rust and
        # TypeScript repos.
        for command in ('cd /app && timeout 120 g++ -std=c++23 -I/app/include -o /tmp/t3 /tmp/t3.cpp 2>&1 | head -20',
                        'timeout 120 g++ -std=c++23 -I/app/include -fsyntax-only /tmp/t.cpp 2>&1 | grep -m5 error',
                        'date -u && timeout 60 g++ -std=c++23 -fsyntax-only /app/include/glaze/glaze.hpp',
                        'clang++ -std=c++20 a.cpp', 'gcc -c x.c', 'go test ./...', 'cd /app && go build ./...',
                        'cargo test --lib', 'timeout 600 cargo build --release', 'npm test', 'pnpm run build',
                        'yarn test --runInBand', 'npx vitest run', 'npx tsc --noEmit', 'tsc -p .', 'node --test'):
            self.assertRegex(command, HEAVY, command)

    def test_the_build_script_of_programbench_matches(self):
        # pb-team-01, 2026-12-12: 55 of 171 builds went through ./compile.sh, which no gate saw
        for command in ('./compile.sh', 'cd /workspace && ./compile.sh && python3 /orgbench/tools/compare.py a.txt',
                        'chmod +x compile.sh && ./compile.sh 2>&1 | tail -5', 'bash compile.sh', 'timeout 300 sh compile.sh'):
            self.assertRegex(command, HEAVY, command)
        for command in ('cat compile.sh', 'chmod +x compile.sh', 'git add compile.sh src', 'cp compile.sh /tmp/ours/'):
            self.assertNotRegex(command, HEAVY, command)

    def test_reading_and_configuring_do_not_match(self):
        for command in ('grep -n pytest setup.cfg', 'cat Makefile', 'echo make it so', 'mkdir -p build',
                        'cmake -S . -B build', 'sed -n 1,40p test/test_data.py', 'ls build', 'which g++',
                        'echo use g++ here', 'go mod tidy', 'cargo --version', 'npm install', 'npx prettier .',
                        'grep -rn clang docs'):
            self.assertNotRegex(command, HEAVY, command)

    def test_every_gate_uses_the_same_pattern(self):
        books = {name: json.loads((BOOKS / name / 'rules.json').read_text(encoding='utf-8'))['rules']
                 for name in ('relic-pre', 'relic-post', 'owner-gates', 'finance-gates')}
        gates = [r['match'] for rules in books.values() for r in rules
                 if r.get('kind') in ('approval', 'require_before') and 'cmake' in r.get('match', '')]
        self.assertEqual(len(gates), 5)
        self.assertEqual(set(gates), {HEAVY})

    def test_pre_reform_halves_split_relic_pre_exactly(self):
        def rules(name):
            return json.loads((BOOKS / name / 'rules.json').read_text(encoding='utf-8'))['rules']
        pre, guidance, gates = rules('relic-pre'), rules('relic-pre-guidance'), rules('relic-pre-gates')
        self.assertEqual(guidance, [r for r in pre if r['kind'] == 'guidance'])
        self.assertEqual(gates, [r for r in pre if r['kind'] != 'guidance'])
        self.assertEqual((len(guidance), len(gates)), (19, 4))
        self.assertEqual({r['kind'] for r in gates}, {'deny', 'require_before', 'approval'})
        for name in ('relic-pre-guidance', 'relic-pre-gates'):
            loaded, errors = rules_mod.load_folder(BOOKS / name)
            self.assertEqual(errors, [])
            self.assertEqual(len(loaded), len(rules(name)))


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()

    def engine(self, rules, members=('r1', 'r2'), owner_delay=0.0):
        return RuleEngine(rules, list(members), owner_delay, clock=self.clock)

    def test_no_rules_allows_everything(self):
        self.assertEqual(self.engine([]).check('r1', 'run', 'rm -rf /app').action, 'allow')

    def test_deny_matches_the_command_or_the_path(self):
        engine = self.engine(book(
            {'id': 'd', 'kind': 'deny', 'tool': 'run', 'text': 'no heredocs', 'match': '<<'},
            {'id': 'w', 'kind': 'deny', 'tool': 'write_file', 'text': 'not the tests', 'match': '^tests/'}))
        self.assertEqual(engine.check('r1', 'run', "cat > a.py <<'EOF'").action, 'deny')
        self.assertEqual(engine.check('r1', 'write_file', 'mkdir -p x && cat > x', 'tests/t.py').action, 'deny')
        self.assertEqual(engine.check('r1', 'write_file', 'cat << nothing', 'src/a.py').action, 'allow')
        self.assertEqual(engine.summary()['ledger']['d']['denied'], 1)

    def test_require_before_self_and_freshness(self):
        engine = self.engine(book({'id': 'rb', 'kind': 'require_before', 'tool': 'run', 'text': 'check first',
                                   'match': 'pytest', 'before': 'cat running', 'before_within_sec': 60}))
        self.assertEqual(engine.check('r1', 'run', 'pytest').action, 'deny')
        engine.record('r2', 'run', 'cat running')
        self.assertEqual(engine.check('r1', 'run', 'pytest').action, 'deny')  # r2's check does not count for r1
        engine.record('r1', 'run', 'cat running')
        self.assertEqual(engine.check('r1', 'run', 'pytest').action, 'allow')
        self.clock.now += 61
        self.assertEqual(engine.check('r1', 'run', 'pytest').action, 'deny')

    def test_approval_by_another_member(self):
        engine = self.engine(book({'id': 'gate', 'kind': 'approval', 'tool': 'run', 'text': 'ask',
                                   'match': 'pytest'}))
        first = engine.check('r1', 'run', 'pytest -q')
        self.assertEqual((first.action, first.request), ('hold', 'q1'))
        self.assertEqual(engine.check('r1', 'run', 'pytest -q').action, 'hold')          # still waiting, no new request
        self.assertFalse(engine.decide('r1', 'q1', True)[0])                               # not your own
        self.assertIn('q1 from r1', engine.reviews('r2'))
        self.clock.now += 40
        self.assertTrue(engine.decide('r2', 'q1', True, 'ok')[0])
        self.assertEqual(engine.check('r1', 'run', 'pytest -x').action, 'hold')          # another command: new request
        self.clock.now += 5
        ran = engine.check('r1', 'run', 'pytest -q')
        self.assertEqual((ran.action, ran.request), ('approved', 'q1'))
        self.assertEqual(engine.check('r1', 'run', 'pytest -q').action, 'hold')          # one approval, one run
        ledger = engine.summary()['ledger']['gate']
        self.assertEqual((ledger['held'], ledger['held_again'], ledger['approved_by_member'],
                          ledger['ran_after_approval']), (3, 1, 1, 1))
        self.assertEqual((ledger['wait_to_decision_sec'], ledger['wait_to_run_sec']), (40.0, 45.0))

    def test_reject_and_expiry(self):
        engine = self.engine(book({'id': 'gate', 'kind': 'approval', 'tool': 'run', 'text': 'ask',
                                   'match': 'make', 'wait_limit_sec': 60}))
        engine.check('r1', 'run', 'make')
        engine.decide('r2', 'q1', False, 'not now')
        again = engine.check('r1', 'run', 'make')
        self.assertEqual(again.request, 'q2')
        self.assertIn('was rejected: not now', again.message)
        self.assertIn('q2, rule gate: pending', engine.reviews('r1'))
        self.clock.now += 61
        self.assertNotIn('q2, rule gate: pending', engine.reviews('r1'))
        summary = engine.summary()
        self.assertEqual(summary['ledger']['gate']['expired'], 1)
        self.assertEqual(summary['ledger']['gate']['rejected'], 1)

    def test_owner_approves_after_the_delay_or_never(self):
        rules = book({'id': 'o', 'kind': 'approval', 'tool': 'run', 'approver': 'owner', 'text': 'owner ok',
                      'match': 'pytest', 'wait_limit_sec': 600})
        engine = self.engine(rules, owner_delay=30)
        self.assertEqual(engine.check('r1', 'run', 'pytest').action, 'hold')
        self.assertFalse(engine.decide('r2', 'q1', True)[0])                              # only the owner
        self.clock.now += 29
        self.assertEqual(engine.check('r1', 'run', 'pytest').action, 'hold')
        self.clock.now += 1
        self.assertEqual(engine.check('r1', 'run', 'pytest').action, 'approved')
        never = self.engine(rules, owner_delay=None)
        never.check('r1', 'run', 'pytest')
        self.clock.now += 599
        self.assertEqual(never.check('r1', 'run', 'pytest').action, 'hold')
        self.clock.now += 2
        self.assertEqual(never.summary()['ledger']['o']['expired'], 1)

    def test_a_solo_member_waits_for_the_owner(self):
        engine = self.engine(book({'id': 'gate', 'kind': 'approval', 'tool': 'run', 'text': 'ask',
                                   'match': 'pytest'}), members=('r1',), owner_delay=10)
        engine.check('r1', 'run', 'pytest')
        self.clock.now += 10
        self.assertEqual(engine.check('r1', 'run', 'pytest').action, 'approved')
        self.assertEqual(engine.summary()['ledger']['gate']['approved_by_owner'], 1)

    def test_rule_scope_covers_the_next_command_under_the_rule(self):
        engine = self.engine(book({'id': 'gate', 'kind': 'approval', 'tool': 'run', 'text': 'ask',
                                   'match': 'pytest', 'approval_scope': 'rule'}))
        self.assertEqual(engine.check('r1', 'run', 'pytest -q').request, 'q1')
        held = engine.check('r1', 'run', 'pytest -x tests/a.py')                       # same rule: same request
        self.assertEqual((held.action, held.request), ('hold', 'q1'))
        self.assertIn('send a command under this rule again', held.message)
        engine.decide('r2', 'q1', True)
        self.assertEqual(engine.check('r1', 'run', 'cd /app && pytest -k fast').action, 'approved')
        self.assertEqual(engine.check('r1', 'run', 'pytest -k fast').action, 'hold')    # one approval, one run
        self.assertEqual(engine.check('r2', 'run', 'pytest').request, 'q3')            # not r2's approval

    def test_department_approvers(self):
        rules = book({'id': 'spend', 'kind': 'approval', 'tool': 'run', 'text': 'finance approves builds',
                      'match': 'make', 'approver': 'finance', 'approval_scope': 'rule'},
                     {'id': 'peer', 'kind': 'approval', 'tool': 'run', 'text': 'a peer approves deletes',
                      'match': 'rm -rf'})
        engine = RuleEngine(rules, ['r1', 'r2', 'f1', 'a1'], 0.0, clock=self.clock,
                            departments={'f1': 'finance', 'a1': 'audit'})
        held = engine.check('r1', 'run', 'make -j2')
        self.assertIn('the finance department (f1)', held.message)
        self.assertFalse(engine.decide('r2', held.request, True)[0])                     # a peer cannot
        self.assertIn('%s from r1' % held.request, engine.reviews('f1'))
        self.assertNotIn('from r1', engine.reviews('r2'))
        self.assertTrue(engine.decide('f1', held.request, True)[0])
        self.assertEqual(engine.check('r1', 'run', 'make test').action, 'approved')
        peer = engine.check('r1', 'run', 'rm -rf build')                                 # member = own department
        self.assertFalse(engine.decide('f1', peer.request, True)[0])
        self.assertTrue(engine.decide('r2', peer.request, True)[0])
        # without a finance department the finance rule is not in force, and it is not shown
        plain = RuleEngine(rules, ['r1', 'r2'], 0.0, clock=self.clock)
        self.assertEqual(plain.check('r1', 'run', 'make').action, 'allow')
        self.assertEqual(plain.summary()['inactive_rules'], ['spend'])
        self.assertNotIn('spend', rules_mod.render(rules, True, 'work', {'work'}))
        self.assertIn('spend (enforced: needs approval by the finance department; one approval covers',
                      rules_mod.render(rules, True, 'work', {'work', 'finance'}))

    def test_rules_for_some_departments_only(self):
        rules = book({'id': 'nofix', 'kind': 'deny', 'tool': 'write_file', 'text': 'auditors do not edit code',
                      'match': '^/app/', 'departments': ['audit']})
        engine = RuleEngine(rules, ['r1', 'a1'], 0.0, clock=self.clock, departments={'a1': 'audit'})
        self.assertEqual(engine.check('r1', 'write_file', 'cat > x', '/app/x.py').action, 'allow')
        self.assertEqual(engine.check('a1', 'write_file', 'cat > x', '/app/x.py').action, 'deny')
        self.assertEqual(rules_mod.render(rules, department='work', present={'work', 'audit'}), '')
        self.assertIn('nofix', rules_mod.render(rules, department='audit', present={'work', 'audit'}))
        _, errors = rules_mod.load(json.dumps({'rules': [{'id': 'x', 'text': 't', 'departments': ['sales']}]}))
        self.assertEqual(len(errors), 1)

    def test_a_rule_can_bind_a_position_in_the_team(self):
        """pb-arms-00, 2026-12-12: as general guidance the roles were not followed. The second member replaced the plan
        after one second, and the member that was to compare only wrote code."""
        rules = book({'id': 'plan-owner', 'kind': 'deny', 'tool': 'write_file', 'text': 'r1 plans', 'match': 'plan\\.md$',
                      'members': ['not-first']},
                     {'id': 'comparer', 'kind': 'deny', 'tool': 'write_file', 'text': 'the last compares',
                      'match': '^(?!/orgbench/|/tmp/)', 'members': ['last']})
        engine = RuleEngine(rules, ['r1', 'r2', 'r3'], 0.0, clock=self.clock)
        for member, path, action in (('r1', '/orgbench/team/plan.md', 'allow'), ('r2', '/orgbench/team/plan.md', 'deny'),
                                     ('r3', '/orgbench/team/plan.md', 'deny'), ('r2', 'src/main.rs', 'allow'),
                                     ('r3', 'src/main.rs', 'deny'), ('r3', '/workspace/src/main.rs', 'deny'),
                                     ('r3', '/orgbench/team/differences.md', 'allow'), ('r3', '/tmp/cases.sh', 'allow')):
            self.assertEqual(engine.check(member, 'write_file', 'cat > x', path).action, action, (member, path))
        alone = RuleEngine(rules, ['r1'], 0.0, clock=self.clock)
        self.assertEqual(alone.check('r1', 'write_file', 'cat > x', 'src/main.rs').action, 'allow')
        text = rules_mod.render(rules, members=['r1', 'r2', 'r3'])
        self.assertIn('plan-owner (enforced for r2, r3: such commands are refused): r1 plans', text)
        self.assertIn('comparer (enforced for r3: such commands are refused)', text)
        for wrong in ({'members': ['boss']}, {'members': []}, {'kind': 'guidance', 'members': ['last']}):
            _, errors = rules_mod.load(json.dumps({'rules': [dict({'id': 'x', 'kind': 'deny', 'text': 't', 'match': 'a'}, **wrong)]}))
            self.assertEqual(len(errors), 1, wrong)

    def test_a_book_can_give_each_position_a_role(self):
        text = json.dumps({'roles': {'first': '{first} leads {owners}.', 'middle': 'Own parts; {last} compares.',
                                     'last': 'Compare.'}, 'rules': [{'id': 'a', 'text': 'b'}]})
        roles, errors = rules_mod.load_roles(text)
        self.assertEqual(errors, [])
        names = ['r1', 'r2', 'r3', 'r4']
        self.assertEqual([rules_mod.role_for(roles, n, names) for n in names],
                         ['r1 leads r1, r2, r3.', 'Own parts; r4 compares.', 'Own parts; r4 compares.', 'Compare.'])
        self.assertEqual(rules_mod.role_for(roles, 'r1', ['r1']), '')        # alone there is nobody to share roles with
        self.assertEqual(rules_mod.load_roles('{"rules": []}'), ({}, []))
        self.assertEqual(rules_mod.load_roles(''), ({}, []))
        for wrong in ('{"roles": {"boss": "x"}}', '{"roles": []}', '{"roles": {"first": 3}}',
                      json.dumps({'roles': {'first': 'x' * 2001}})):
            self.assertEqual((rules_mod.load_roles(wrong)[0], len(rules_mod.load_roles(wrong)[1])), ({}, 1), wrong[:40])

    def test_plan_books(self):
        for book in ('plan-and-compare', 'plan-and-check'):
            with self.subTest(book):
                self.check_plan_book(book)
        enforced = [[{k: r[k] for k in ('kind', 'tool', 'match', 'members', 'before') if k in r} for r in json.loads(
            (BOOKS / book / 'rules.json').read_text(encoding='utf-8'))['rules'] if r['kind'] != 'guidance']
                    for book in ('plan-and-compare', 'plan-and-check')]
        self.assertEqual(*enforced)                     # the two books differ in their words only

    def check_plan_book(self, book):
        rules, errors = rules_mod.load_folder(BOOKS / book)
        roles, role_errors = rules_mod.load_roles((BOOKS / book / 'rules.json').read_text(encoding='utf-8'))
        self.assertEqual((errors, role_errors, sorted(roles)), ([], [], ['first', 'last', 'middle']))
        engine = RuleEngine(rules, ['r1', 'r2', 'r3'], 0.0, clock=self.clock)
        self.assertEqual(engine.check('r1', 'write_file', 'cat > x', 'Cargo.toml').action, 'deny')      # no plan yet
        self.assertEqual(engine.check('r2', 'write_file', 'cat > x', '/orgbench/team/plan.md').action, 'deny')
        engine.record('r2', 'run', 'cat /orgbench/team/plan.md')                                        # reading is no plan
        self.assertEqual(engine.check('r2', 'write_file', 'cat > x', 'src/main.rs').action, 'deny')
        engine.record('r1', 'write_file', 'cat > x', '/orgbench/team/plan.md')
        for member, path, action in (('r1', 'Cargo.toml', 'allow'), ('r2', 'src/main.rs', 'allow'), ('r3', 'src/main.rs', 'deny'),
                                     ('r3', '/orgbench/team/cases/run.sh', 'allow')):
            self.assertEqual(engine.check(member, 'write_file', 'cat > x', path).action, action, (member, path))
        for command, action in (("sed -i 's/a/b/' src/main.rs", 'deny'), ('cargo init --bin /workspace', 'deny'),
                                ('cd /workspace && git commit -qam x', 'deny'), ("sed -i 's/a/b/' /orgbench/team/cases/run.sh", 'allow'),
                                ("sed -i 's|cp /tmp/a /tmp/b|rm -f /tmp/b \\&\\& cp /tmp/a /tmp/b|' /orgbench/team/run.sh", 'allow'),
                                ("sed -i 's|/tmp/a|/tmp/b|' src/main.rs", 'deny'), ("sed -i 's/a/b/' src/main.rs; cat /tmp/x", 'deny'),
                                ('cd /tmp/ours && git init -q && git add -A', 'allow'), ('cargo build --release', 'allow'),
                                ('./executable init --title x', 'allow'), ("cat src/main.rs | grep -n 'git add'", 'allow')):
            self.assertEqual(engine.check('r3', 'run', command).action, action, command)
            self.assertEqual(engine.check('r2', 'run', command).action, 'allow', command)

    def test_separation_of_duties_book(self):
        rules, errors = rules_mod.load_folder(BOOKS / 'separation-of-duties')
        self.assertEqual(errors, [])
        engine = RuleEngine(rules, ['r1', 'f1', 'a1'], 0.0, clock=self.clock,
                            departments={'f1': 'finance', 'a1': 'audit'})
        for member, path, action in (('r1', '/app/stats.py', 'allow'), ('r1', '/orgbench/report.json', 'allow'),
                                     ('f1', '/app/stats.py', 'deny'), ('f1', 'stats.py', 'deny'),
                                     ('a1', '/orgbench/report.json', 'deny'), ('f1', '/orgbench/team/finance.md', 'allow'),
                                     ('a1', '/orgbench/audit/findings.json', 'allow'), ('a1', '/application/x', 'allow')):
            self.assertEqual(engine.check(member, 'write_file', 'cat > x', path).action, action, (member, path))

    def test_owner_delay_parsing(self):
        self.assertIsNone(rules_mod.parse_owner_delay('never'))
        self.assertEqual(rules_mod.parse_owner_delay('3600'), 3600.0)
        self.assertEqual(rules_mod.parse_owner_delay(None), 0.0)
        with self.assertRaises(ValueError):
            rules_mod.parse_owner_delay('-1')


if __name__ == '__main__':
    unittest.main()
