"""ProgramBench port and grader (scripts/port_programbench.py, scripts/programbench_grade.py), without containers."""
import io
import json
import sys
import tarfile
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import port_programbench as port  # noqa: E402
import programbench_calibrate as calibrate  # noqa: E402
import programbench_grade as grade  # noqa: E402
import program_parts as program  # noqa: E402

PROMPT = '''agent:
  system_template: |
    You are a helpful assistant that can interact with a computer.

    Recreate a program.
    <RULES>
    ## What is NOT allowed

    - Wrapping: `cp $(which nnn) ./executable`
    </RULES>
  instance_template: |
    ## Task context

    See the full rules in the system prompt above. Key points:

    ## Recommended Workflow

    1. Explore

    ## Command Execution Rules

    Each response {{system}}
  step_limit: 1000
'''


class Statement(unittest.TestCase):
    def test_keeps_rules_and_task_and_drops_the_command_format(self):
        text = port.statement(PROMPT)
        self.assertTrue(text.startswith('Recreate a program.\n## What is NOT allowed'))
        self.assertIn('`cp $(which nnn) ./executable`', text)
        self.assertIn('See the full rules above. Key points:', text)
        self.assertIn('1. Explore\n\n## A second copy of the reference executable', text)
        self.assertIn('stands at `/opt/reference/executable`', text)
        self.assertIn('## What is handed in', text)
        for gone in ('helpful assistant', 'RULES>', 'Command Execution', '{{', 'step_limit'):
            self.assertNotIn(gone, text)

    def test_refuses_a_prompt_of_another_form(self):
        with self.assertRaises(ValueError):
            port.statement(PROMPT.replace('## Recommended Workflow', '## Advice'))


class PortPieces(unittest.TestCase):
    def test_short_names(self):
        names = ['astaxie__bat.17d1080', 'sharkdp__bat.f822bd0', 'lua__lua.c6b4848', 'canop__rhit.ae90bcb']
        self.assertEqual([port.short_name(n, names) for n in names], ['astaxie-bat', 'sharkdp-bat', 'lua', 'rhit'])

    def test_ignored_groups_and_tests(self):
        got = port.test_list({'branches': {'a': {'tests': ['x', 'y'], 'ignored_tests': [{'name': 'y', 'reasons': []}]},
                                           'b': {'ignored': True, 'tests': ['z']}}})
        self.assertEqual(got, {'a': {'tests': ['x', 'y'], 'ignored': ['y']}})

    def test_pip_lines_of_a_run_script(self):
        script = ('pip install pytest "pytest-timeout>=2" -q 2>/dev/null || true\n'
                  'python3 -m pip install --quiet pyte; pip3 install pytest-xdist | tail -1\n')
        self.assertEqual(port.pip_packages(script), [['pytest', 'pytest-timeout>=2'], ['pyte'], ['pytest-xdist']])
        files = {'requirements.txt': '# test tools\npytest>=7  # runner\npyyaml\n\n'}
        self.assertEqual(port.pip_packages('pip install -q -r requirements.txt 2>/dev/null || true\n', files),
                         [['pytest>=7', 'pyyaml']])
        for script in ('pip install -r requirements.txt', 'pip install .', 'pip install ./plugin'):
            with self.assertRaises(ValueError):
                port.pip_packages(script)

    def test_pip_lines_with_options_first_and_lines_that_only_print_one(self):
        # xz, 2026-12-12: the words after "pip install" in a message were taken for packages, and xz was not ported
        script = ('#!/bin/bash\n# pip install nothing\n'
                  'pip install -q pytest >/dev/null 2>&1 || {\n'
                  '    echo "Warning: pip install failed, trying with --break-system-packages"\n'
                  '    pip install -q --break-system-packages pytest > /dev/null 2>&1\n}\n'
                  'python3 -m pip -q install -U \\\n    pytest-xdist --retries 3 pyte  # a terminal\n'
                  '(pip install pyyaml)\n')
        self.assertEqual(port.pip_packages(script), [['pytest'], ['pytest'], ['pytest-xdist', 'pyte'], ['pyyaml']])

    def test_the_versions_of_the_image_stay_unless_a_script_names_one(self):
        # caps-log, 2026-12-12: `pip install -U pytest` took the newest pytest, and the image's libtmux plugin broke
        listed = 'pytest==9.0.3\nlibtmux==0.58.0\ntyping_extensions==4.15.0\npytest-xdist==3.8.0\nodd @ file:///x\n'
        self.assertEqual(port.constraints(listed, ['pytest', 'typing-extensions>=4', 'pytest_xdist==3.6.1', 'pyte']),
                         ['libtmux==0.58.0', 'pytest==9.0.3'])

    def test_system_packages_of_a_run_script(self):
        # fselect, 2026-12-12: `set -e` and an apt-get that finds nothing offline cost 1248 of 3115 tests
        script = ('apt-get update -qq && apt-get install -y zip -qq\n'
                  'command -v apt-get >/dev/null 2>&1 && sudo apt install -y --no-install-recommends tmux '
                  'libsqlite3-dev >/dev/null 2>&1 || true\n# apt-get install nothing\necho "apt-get install failed"\n')
        self.assertEqual(port.apt_packages(script), ['libsqlite3-dev', 'tmux', 'zip'])
        self.assertEqual(port.apt_packages('apt-get update -qq 2>/dev/null || true\n'), [])

    def test_run_scripts_are_found_with_and_without_a_leading_dot(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, member in (('a', 'eval/run.sh'), ('b', './eval/run.sh')):
                with tarfile.open(Path(folder) / (name + '.tar.gz'), 'w:gz') as archive:
                    info = tarfile.TarInfo(member)
                    info.size = 4
                    archive.addfile(info, io.BytesIO(name.encode() * 4))
                    for place, text in (('requirements.txt', b'up'), ('eval/requirements.txt', b'in')):
                        extra = tarfile.TarInfo(place)
                        extra.size = len(text)
                        archive.addfile(extra, io.BytesIO(text))
            self.assertEqual(port.run_scripts(Path(folder)), {'a': ('aaaa', {'requirements.txt': 'in', 'run.sh': 'aaaa'}),
                                                              'b': ('bbbb', {'requirements.txt': 'in', 'run.sh': 'bbbb'})})

    def test_scripts_that_the_run_script_calls_are_read_with_it(self):
        # skeema, 2026-12-12: run.sh starts setup_mysql.sh, which installs the MySQL server
        with tempfile.TemporaryDirectory() as folder:
            with tarfile.open(Path(folder) / 'a.tar.gz', 'w:gz') as archive:
                for name, text in (('eval/run.sh', 'bash setup_mysql.sh || true\npip install pymysql\n'),
                                   ('eval/setup_mysql.sh', 'apt-get install -y mysql-server\n'),
                                   ('eval/unused.sh', 'apt-get install -y emacs\n')):
                    info = tarfile.TarInfo(name)
                    info.size = len(text)
                    archive.addfile(info, io.BytesIO(text.encode()))
            script, files = port.run_scripts(Path(folder))['a']
            self.assertEqual((port.apt_packages(script), port.pip_packages(script, files)), (['mysql-server'], [['pymysql']]))

    def test_task_toml_is_offline_and_pinned_for_both_containers(self):
        about = {'repository': 'o/p', 'commit': 'c', 'language': 'rs', 'difficulty': 'easy'}
        got = tomllib.loads(port.task_toml('p', 'o__p.1', about, 'x@sha256:1', ('r', 't'), 12, 8, 16384))
        for part in (got['environment'], got['verifier']['environment']):
            self.assertEqual((part['docker_image'], part['network_mode'], part['cpus']), ('x@sha256:1', 'no-network', 8))
        self.assertEqual((got['agent']['user'], got['verifier']['environment_mode']), ('agent', 'separate'))
        self.assertIn('--exclude=./executable', got['verifier']['collect'][0]['command'])
        self.assertEqual(got['verifier']['collect'][0]['user'], 'root')     # the reference is unreadable for the solver
        self.assertEqual(got['metadata']['orgbench_port']['repository'], '/workspace')


    def test_files_keep_a_second_copy_for_the_solver_only(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder)
            port.write_files(dest, lambda path, text: (dest / path).write_text(text, encoding='utf-8', newline='\n'),
                             'x = 1\n', PROMPT)
            solver = (dest / 'environment' / 'docker-compose.yaml').read_text(encoding='utf-8')
            self.assertIn('    post_start:\n      - command: ["install", "-D", "-m", "0111", "/workspace/executable", '
                          '"/opt/reference/executable"]\n        user: root\n', solver)
            self.assertNotIn('reference/executable', (dest / 'tests' / 'docker-compose.yaml').read_text(encoding='utf-8'))
            self.assertTrue((dest / 'tests' / 'grade.py').exists())


class Grade(unittest.TestCase):
    XML = ('<testsuites><testsuite><testcase classname="t.m" name="ok"/><testcase classname="t.m" name="bad"><failure '
           'message="m">x</failure></testcase><testcase classname="t.m" name="gone"><error message="failed on setup with '
           '&quot;worker \'gw1\' crashed while running&quot;"/></testcase><testcase classname="t.m" name="skip"><skipped/>'
           '</testcase><testcase classname="t.m" name="twice"/><testcase classname="t.m" name="twice"><failure/></testcase>'
           '</testsuite></testsuites>')

    def test_statuses(self):
        self.assertEqual(grade.parse_results(self.XML), {'t.m.ok': 'passed', 't.m.bad': 'failure', 't.m.gone': 'error',
                                                         't.m.skip': 'skipped', 't.m.twice': 'failure'})
        self.assertEqual(grade.worker_crashes(self.XML), 1)

    def test_score_counts_missing_tests_and_leaves_ignored_ones_out(self):
        groups = {'a': {'tests': ['x', 'y', 'z', 'x'], 'ignored': ['z']}, 'b': {'tests': ['w'], 'ignored': []}}
        report, passed, counted = grade.score(groups, {'a': {'x': 'passed', 'z': 'passed', 'extra': 'passed'}})
        self.assertEqual((passed, counted), (1, 3))
        self.assertEqual(report, {'a': {'tests': 2, 'passed': 1, 'missing': 1}, 'b': {'tests': 1, 'passed': 0, 'missing': 1}})

    def test_every_group_finds_packages_and_home_as_they_were(self):
        with tempfile.TemporaryDirectory() as folder:
            site, home, saved = (Path(folder) / n for n in ('site', 'home', 'saved'))
            (site / 'pytest').mkdir(parents=True)
            (site / 'pytest' / 'version').write_text('9.0.3')
            (home / '.config').mkdir(parents=True)
            grade.save_places([site, home], saved)
            (site / 'pytest' / 'version').write_text('9.2.0')
            (site / 'pytest_randomly.py').write_text('')
            (home / '.config' / 'tool').mkdir()
            (home / 'left').write_text('x')
            for _ in range(2):
                grade.restore_places([site, home], saved)
                found = sorted(p.relative_to(folder).as_posix() for p in (*site.rglob('*'), *home.rglob('*')))
                self.assertEqual(found, ['home/.config', 'site/pytest', 'site/pytest/version'])
                self.assertEqual((site / 'pytest' / 'version').read_text(), '9.0.3')

    def test_groups_that_install_system_packages_come_last(self):
        self.assertEqual(grade.in_order({'a': {}, 'b': {}, 'c': {}, 'd': {}}, {'b': ['zip']}), ['a', 'c', 'd', 'b'])
        self.assertEqual(grade.in_order({'b': {}, 'a': {}}, None), ['b', 'a'])

    def test_prebuilt_binaries_are_recognised(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, data, elf in (('a', b'\x7fELF\x02', True), ('b', b'#!/bin/sh\n', False), ('c', b'', False)):
                (Path(folder) / name).write_bytes(data)
                self.assertEqual(grade.is_elf(Path(folder) / name), elf)


class Calibrate(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / 'ported' / 'p' / 'tests').mkdir(parents=True)
        self.tests = self.root / 'ported' / 'p' / 'tests' / 'tests.json'
        self.tests.write_text(json.dumps({'hashes': [], 'groups': {
            'a': {'tests': ['t%d' % n for n in range(40)], 'ignored': ['t39']}}}), encoding='utf-8')
        (self.root / 'ported' / 'p' / 'task.toml').write_text('[metadata]\ntests = 39\n', encoding='utf-8')

    def run_of(self, number, failing):
        place = self.root / 'adm' / 'jobs' / ('programbench-p-oracle-%d' % number) / 'p__x' / 'verifier'
        place.mkdir(parents=True)
        (place / 'report.json').write_text(json.dumps({'reference_run': True, 'build': 'ok'}), encoding='utf-8')
        (place / 'results.json').write_text(json.dumps({'a': {'t%d' % n: 'failure' if n in failing else 'passed'
                                                              for n in range(39)}}), encoding='utf-8')

    def test_tests_the_original_program_fails_once_are_left_out(self):
        self.run_of(1, {3})
        self.run_of(2, set())
        row = calibrate.calibrate(self.root / 'ported' / 'p', [self.root / 'adm'], 0.95)
        self.assertEqual((row['runs'], row['tests'], row['left_out'], row['fits']), (2, 39, 1, True))
        group = json.loads(self.tests.read_text(encoding='utf-8'))['groups']['a']
        self.assertEqual((group['ignored'], group['ignored_here']), (['t39', 't3'], ['t3']))
        self.assertIn('tests = 38', (self.root / 'ported' / 'p' / 'task.toml').read_text(encoding='utf-8'))
        self.assertEqual(calibrate.calibrate(self.root / 'ported' / 'p', [self.root / 'adm'], 0.95)['left_out'], 1)

    def test_a_task_that_does_not_fit_stays_as_it_is(self):
        self.run_of(1, {1, 2, 3})
        before = self.tests.read_text(encoding='utf-8')
        self.assertFalse(calibrate.calibrate(self.root / 'ported' / 'p', [self.root / 'adm'], 0.95)['fits'])
        self.assertEqual(self.tests.read_text(encoding='utf-8'), before)


class ProgramParts(unittest.TestCase):
    TEXT = 'Usage: prog [OPTIONS] <FILE>\n  sort   Order the records by name\n  --in-place  edit files in place\n'

    def parts(self, **change):
        parts = [{'title': 'Piece %s' % 'abcd'[n], 'does': 'Orders the records of a file.', 'quotes': ['Order the records by name']}
                 for n in range(4)]
        parts[0].update(change)
        return {'parts': parts}

    def test_accepts_a_grounded_list(self):
        self.assertEqual(program.check_parts(self.parts(does='Provides `sort` and --in-place.'), self.TEXT), [])

    def test_refuses_invented_names_wrong_quotes_and_test_parts(self):
        for change, word in (({'does': 'Provides `merge_records`.'}, 'does not stand'),
                             ({'quotes': ['Order the records by size']}, 'does not contain'),
                             ({'does': 'Writes tests for everything.'}, 'are not parts'),
                             ({'does': 'Comes after part 2.'}, 'order')):
            problems = program.check_parts(self.parts(**change), self.TEXT)
            self.assertTrue(len(problems) == 1 and word in problems[0], problems)

    def test_a_system_to_rebuild_gets_its_own_material_and_heading(self):
        with tempfile.TemporaryDirectory() as folder:
            toml = Path(folder) / 'task.toml'
            toml.write_text('[metadata.orgbench_port]\nsource = "github.com/abundant-ai/swe-marathon"\n', encoding='utf-8')
            self.assertIs(program.kind_of(Path(folder)), program.SYSTEM)
            toml.write_text('[metadata.orgbench_port]\nsource = "github.com/facebookresearch/ProgramBench"\n', encoding='utf-8')
            self.assertIs(program.kind_of(Path(folder)), program.PROGRAM)
        listed = self.parts(quotes=['Order the records by size'])
        self.assertIn('part 1: task.md does not contain', program.check_parts(listed, self.TEXT, 'task.md')[0])
        block = program.render(self.parts()['parts'], program.SYSTEM.header)
        self.assertIn('The system is one deliverable', block)
        self.assertIn('the following 4 parts', block)
        self.assertIn('Piece d', block)
        self.assertNotIn('The program is', block)

    def test_figures(self):
        answer = {'tests': {'a': {'main': 1, 'also': [2]}, 'b': {'main': 1, 'also': [1]}, 'c': {'main': 3, 'also': []},
                            'd': {'main': 0}}}
        got = program.figures(answer, ['a', 'b', 'c', 'd'], 3)
        self.assertEqual((got['largest_part'], got['parts_with_tests'], got['cross_tests'], got['outside_the_list']),
                         (0.5, 2, 0.25, 0.25))
        with self.assertRaises(ValueError):
            program.figures(answer, ['a', 'x', 'y'], 3)

    def test_sample_is_even_and_keeps_small_sets(self):
        self.assertEqual(program.sample(['b', 'a']), ['a', 'b'])
        self.assertEqual(program.sample(list(range(1000)), 4), [0, 250, 500, 750])


if __name__ == '__main__':
    unittest.main()
