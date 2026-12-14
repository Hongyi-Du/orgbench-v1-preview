import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import regrade  # noqa: E402

PATCH = ('diff --git a/go/a.go b/go/a.go\nindex 1..2 100644\n--- a/go/a.go\n+++ b/go/a.go\n@@ -1 +1 @@\n-x\n+y\n'
         'diff --git a/old name.go b/new name.go\nsimilarity index 90%\nrename from old name.go\nrename to new name.go\n'
         'diff --git a/go/b.go b/go/b.go\nnew file mode 100644\n--- /dev/null\n+++ b/go/b.go\n@@ -0,0 +1 @@\n'
         '+diff --git a/trap.go b/trap.go\n')


class SplitPatch(unittest.TestCase):
    def test_pieces_rebuild_the_patch(self):
        pieces = regrade.split_patch(PATCH)
        self.assertEqual([p[:2] for p in pieces],
                         [('go/a.go', 'go/a.go'), ('old name.go', 'new name.go'), ('go/b.go', 'go/b.go')])
        self.assertEqual(''.join(p[2] for p in pieces), PATCH)

    def test_files_left_out(self):
        rest, unknown = regrade.without_files(PATCH, ['old name.go', 'go/b.go', 'missing.go'])
        self.assertEqual([p[0] for p in regrade.split_patch(rest)], ['go/a.go'])
        self.assertEqual(unknown, ['missing.go'])


class ErrorLines(unittest.TestCase):
    def test_go_build_output_without_the_package_line(self):
        log = ('### CMD: go test -json ./a\n'
               '{"ImportPath":"x [x.test]","Action":"build-output","Output":"# x [x.test]\\n"}\n'
               '{"ImportPath":"x [x.test]","Action":"build-output","Output":"a_test.go:3:9: undefined: Foo\\n"}\n'
               '{"Action":"output","Package":"x","Output":"FAIL\\tx [build failed]\\n"}\n')
        self.assertEqual(regrade.error_lines(log), ['a_test.go:3:9: undefined: Foo'])

    def test_maven_pytest_and_compilers(self):
        log = ('[ERROR] /w/T.java:[406,50] cannot find symbol\n[ERROR]   symbol:   class EventTimeManager\n'
               "E   ImportError: cannot import name 'f' from 'sklearn.utils'\nerror[E0432]: unresolved import `a::b`\n"
               'x.c:4:1: error: unknown type name\n[ERROR] -> [Help 1]\nall good\n')
        self.assertEqual(len(regrade.error_lines(log)), 5)

    def test_go_before_json_build_output(self):
        log = '# k8s.io/x [k8s.io/x.test]\npkg/a_test.go:73:18: undefined: getIPTables\nFAIL\tk8s.io/x [build failed]\n'
        self.assertEqual(regrade.error_lines(log), ['pkg/a_test.go:73:18: undefined: getIPTables'])

    def test_each_error_once(self):
        self.assertEqual(len(regrade.error_lines('x.c:4:1: error: a\nx.c:4:1: error: a\n')), 1)


if __name__ == '__main__':
    unittest.main()
