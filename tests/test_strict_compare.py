"""rulebooks/strict-compare: the comparison tool the members get, the book around it, and books joined with +."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from orgbench_preview import harness, rules

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / 'rulebooks' / 'strict-compare' / 'tools' / 'compare.py'


def record(stdout=b'', stderr=b'', code=0, **files):
    return {'exit': code, 'stdout': stdout, 'stderr': stderr, 'files': {k.replace('_', '.'): v for k, v in files.items()}}


class ToolTest(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('compare_tool', TOOL)
        self.tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.tool)

    def test_cases(self):
        with tempfile.TemporaryDirectory() as folder:
            first, second = Path(folder) / 'a.txt', Path(folder) / 'b.txt'
            first.write_text('a comment\n### help\n$P --help\n\n### empty\n\n###   two lines\n$P init\n$P build # x\n', encoding='utf-8')
            second.write_text('###\n$P -V', encoding='utf-8')
            self.assertEqual(self.tool.read_cases([first, second]),
                             [('help', '$P --help\n'), ('two lines', '$P init\n$P build # x\n'), ('(no name)', '$P -V\n')])

    def test_every_kind_of_difference_is_told(self):
        reference = record(b'done\nRemoved 2 files\n', b'[INFO] x\n', 101, a_txt=b'1\n', b_txt=b'2\n', c_bin=b'\0\1')
        ours = record(b'done\n', b'', 1, a_txt=b'1\n', b_txt=b'3\n', c_bin=b'\0\2', d_txt=b'')
        told = '\n'.join(self.tool.differences(reference, reference, ours, 12))
        for text in ('exit code: reference 101, ours 1', 'stdout:', '-Removed 2 files', 'stderr:', '-[INFO] x',
                     'only ours writes: d.txt', 'file b.txt:', '-2', '+3', 'file c.bin:', 'binary content differs'):
            self.assertIn(text, told)
        self.assertNotIn('a.txt', told)
        self.assertEqual(self.tool.differences(reference, reference, dict(reference), 12), [])
        fewer = dict(reference, files={})
        self.assertIn('only the reference writes: a.txt, b.txt, c.bin', self.tool.differences(reference, reference, fewer, 12))

    def test_what_changes_in_the_reference_itself_is_masked_not_hidden(self):
        first, second = record(b'12:01 ready 5\n'), record(b'12:02 ready 5\n')
        self.assertEqual(self.tool.differences(first, second, record(b'12:09 ready 7\n'), 12), [])
        self.assertIn('-##:## ready #'.replace('##', '#'), '\n'.join(self.tool.differences(first, second, record(b'ready\n'), 12)))
        wild = record(b'abc\n'), record(b'xyz\n')
        self.assertIn('compare by eye', '\n'.join(self.tool.differences(*wild, record(b'klm\n'), 12)))
        self.assertEqual(self.tool.differences(record(b'5\n'), record(b'5\n'), record(b'6\n'), 12)[0], 'stdout:')   # steady digits count

    def test_long_differences_are_cut(self):
        told = self.tool.differences(record(b'x\n' * 100), record(b'x\n' * 100), record(), 12)
        self.assertEqual(len(told), 14)
        self.assertIn('more lines', told[-1])

    def test_commands_of_a_help_text(self):
        clap = 'Does x\n\nUsage: x [COMMAND]\n\nCommands:\n  init   Makes a folder\n  build  Builds\n           and more\n  help   Print this\n\nOptions:\n  -h, --help  Print\n'
        cobra = 'Usage:\n  x [command]\n\nAvailable Commands:\n  add         Add a thing\n  list-all    List\n\nFlags:\n  -v, --verbose\n'
        self.assertEqual(self.tool.commands_of(clap), ['init', 'build'])
        self.assertEqual(self.tool.commands_of(cobra), ['add', 'list-all'])
        self.assertEqual(self.tool.commands_of('Usage: x [OPTION]... FILE\n  -n  number the lines\n'), [])

    def test_coverage_names_commands_and_options_without_a_case(self):
        texts = {'': 'Usage: x [--quiet] [--help]', 'build': '  -d, --dest-dir DIR  see --open\n  -o, --open  Opens it\n  -V, --version  x',
                 'clean': '--all', 'serve': '--port'}
        cases = [('a', '$P build --dest-dir out\n'), ('b', '$P clean --all\n$P build')]
        self.assertEqual(self.tool.option_groups(texts['build']), [('-d', '--dest-dir'), ('-o', '--open'), ('-V', '--version')])
        self.assertEqual(self.tool.uncovered(texts, cases), {'': ['--quiet'], 'build': ['-o/--open'], 'serve': None})


class BookTest(unittest.TestCase):
    def install(self, book):
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder) / 'harness'
            repo.mkdir()
            harness.git(repo, 'init', '-q')
            # as harness.init does: a fresh machine (a CI runner) has no global git identity, and commit needs one
            for key, value in (('user.name', 'improver'), ('user.email', 'improver@localhost')):
                harness.git(repo, 'config', key, value)
            harness.install_rulebook(repo, book)
            tools = sorted(p.name for p in (repo / 'tools').rglob('*')) if (repo / 'tools').exists() else []
            return harness.read_folder(repo), tools

    def test_the_book_alone(self):
        found, tools = self.install('strict-compare')
        self.assertEqual((found['rule_errors'], found['errors'], tools), ([], [], ['compare.py']))
        self.assertEqual([r['id'] for r in found['rules']], ['instrument', 'cases', 'closed'])
        self.assertEqual(found['roles'], {})

    def test_joined_with_every_organization(self):
        for book in ('plan-and-compare', 'plan-and-check', 'relic-pre', 'relic-post'):
            alone, _ = self.install(book)
            both, tools = self.install(book + '+strict-compare')
            self.assertEqual((both['rule_errors'], both['errors'], tools), ([], [], ['compare.py']), book)
            self.assertEqual(both['rules'][:len(alone['rules'])], alone['rules'])
            self.assertEqual([r['id'] for r in both['rules'][len(alone['rules']):]], ['instrument', 'cases', 'closed'])
            self.assertEqual(both['roles'], alone['roles'])

    def test_no_organization_holds_up_a_comparison(self):
        """The instrument itself is never refused or held for approval; only builds and the like are (relic-pre)."""
        for book in ('plan-and-compare', 'plan-and-check', 'relic-pre', 'relic-post', 'owner-gates'):
            found, _ = self.install(book + '+strict-compare')
            engine = rules.RuleEngine(found['rules'], ['r1', 'r2', 'r3'], 0.0)
            for member in ('r1', 'r2', 'r3'):
                for command in ('python3 /orgbench/tools/compare.py /orgbench/team/cases/*.txt --ours ./executable',
                                'cd /workspace && python3 /orgbench/tools/compare.py --coverage /orgbench/team/cases/cli.txt'):
                    self.assertEqual(engine.check(member, 'run', command).action, 'allow', (book, member, command))

    def test_books_that_contradict_each_other_are_refused(self):
        for books in (('plan-and-compare', 'plan-and-check'), ('strict-compare', 'strict-compare')):
            with self.assertRaises(ValueError):
                self.install('+'.join(books))
        with self.assertRaises(FileNotFoundError):
            self.install('plan-and-compare+nothing')
        one = {'rules': [{'id': 'a', 'text': 'x'}], 'roles': {'first': 'x'}}
        with self.assertRaises(ValueError):
            harness.join_rulebooks([one, {'rules': [{'id': 'b', 'text': 'x'}], 'roles': {'last': 'y'}}])
        self.assertEqual(json.loads(json.dumps(harness.join_rulebooks([one, {'about': 'z', 'rules': []}]))),
                         {'about': ' | z', 'roles': {'first': 'x'}, 'rules': [{'id': 'a', 'text': 'x'}]})


if __name__ == '__main__':
    unittest.main()
