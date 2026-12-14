"""Names that hidden tests need and nobody told the solver (scripts/unstated_names.py)."""
import gzip
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import unstated_names  # noqa: E402


def new_file(path, text):
    lines = text.strip('\n').split('\n')
    return ('diff --git a/%s b/%s\nnew file mode 100644\n--- /dev/null\n+++ b/%s\n@@ -0,0 +1,%d @@\n' % (
        path, path, path, len(lines))) + ''.join('+%s\n' % x for x in lines)


GO_CODE = new_file('pkg/proxy/nft/proxier.go', '''
package nft
type Proxier struct {
\tstaleChains map[string]bool
}
func markChain(name string) string { return name }
''')
GO_TEST = new_file('pkg/proxy/nft/proxier_test.go', '''
package nft
func TestMark(t *testing.T) {
\tgot := markChain("a") // calls markChain
\tvar localOnly int
}
''') + new_file('pkg/other/other_test.go', '''
package other
func TestOther(t *testing.T) { println("markChain") }
''')
JAVA_CODE = new_file('core/src/main/java/org/acme/time/fn/Clock.java', '''
package org.acme.time.fn;
public interface Clock {
    long ticksOf(String name);
}
''')
JAVA_TEST = new_file('core/src/test/java/org/acme/ClockTest.java', '''
package org.acme;
import org.acme.time.fn.Clock;
class ClockTest { void testTicks(Clock clock) { clock.ticksOf("x"); } }
''')
PY_CODE = new_file('pkg/routing.py', '''
def process_routing(obj, method, callee=None):
    return obj
def helper_name():
    return 1
''')
PY_TEST = new_file('pkg/tests/test_routing.py', '''
import pkg.routing
def test_plain():
    value = 1
def test_keyword():
    pkg.routing.process_routing(1, 2,
        callee="fit")
def test_helper():
    helper_name = 3
    assert helper_name
''')


class UnstatedNames(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def audit(self, statement, reference, tests, fail_to_pass, words=None, files=()):
        task = self.root / 'task_1'
        for sub in ('solution', 'tests/private'):
            (task / sub).mkdir(parents=True, exist_ok=True)
        (task / 'instruction.md').write_text(statement, encoding='utf-8')
        (task / 'solution' / 'solution.patch').write_text(reference, encoding='utf-8')
        (task / 'tests' / 'private' / 'eval_tests.patch').write_text(tests, encoding='utf-8')
        (task / 'tests' / 'private' / 'spec.json').write_text(json.dumps({'fail_to_pass': fail_to_pass}), encoding='utf-8')
        if words is None:
            return unstated_names.audit(task)
        for kind, entries in (('words', words), ('files', files)):
            with gzip.open(self.root / ('task_1.%s.gz' % kind), 'wt', encoding='utf-8') as f:
                f.write('\n'.join(entries) + '\n')
        return unstated_names.audit(task, self.root)

    def test_go_one_unstated_name_costs_every_test_of_the_directory(self):
        ids = ['k8s.io/kubernetes/pkg/proxy/nft::TestMark', 'k8s.io/kubernetes/pkg/other::TestOther']
        got = self.audit('Add an nft proxy.', GO_CODE, GO_TEST, ids)
        self.assertEqual(list(got['unstated']), ['markChain'])
        self.assertEqual((got['blocked'], got['reachable']), ([ids[0]], 0.5))
        self.assertEqual(self.audit('Add an nft proxy with `markChain`.', GO_CODE, GO_TEST, ids)['unstated'], {})

    def test_a_word_of_the_starting_repository_is_known(self):
        ids = ['k8s.io/kubernetes/pkg/proxy/nft::TestMark']
        code, test = GO_CODE.replace('markChain', 'MarkChain'), GO_TEST.replace('markChain', 'MarkChain')
        self.assertEqual(self.audit('Add an nft proxy.', code, test, ids, ['MarkChain'])['unstated'], {})
        self.assertEqual(list(self.audit('Add an nft proxy.', code, test, ids, ['mark'])['unstated']), ['MarkChain'])

    def test_go_directory_is_new_only_when_the_repository_lacks_it(self):
        ids, said = ['k8s.io/kubernetes/pkg/proxy/nft::TestMark'], 'Add a proxy with `markChain`.'
        self.assertEqual(list(self.audit(said, GO_CODE, GO_TEST, ids, ['x'], ['pkg/proxy/ipvs/doc.go'])['unstated']),
                         ['module pkg/proxy/nft'])
        self.assertEqual(self.audit(said + ' nft', GO_CODE, GO_TEST, ids, ['x'], ['pkg/proxy/ipvs/doc.go'])['unstated'], {})
        self.assertEqual(self.audit(said, GO_CODE, GO_TEST, ids, ['x'], ['pkg/proxy/nft/doc.go'])['unstated'], {})

    def test_a_private_go_name_is_not_known_from_elsewhere(self):
        ids = ['k8s.io/kubernetes/pkg/proxy/nft::TestMark']
        code, test = GO_CODE.replace('markChain', 'MarkChain'), GO_TEST.replace('markChain', 'MarkChain')
        self.assertEqual(list(self.audit('Add an nft proxy.', GO_CODE, GO_TEST, ids, ['markChain'])['unstated']), ['markChain'])
        self.assertEqual(self.audit('Add an nft proxy.', code, test, ids, ['MarkChain'])['unstated'], {})

    def test_changed_parameters_must_be_given(self):
        code = ('diff --git a/pkg/graph/build.go b/pkg/graph/build.go\n--- a/pkg/graph/build.go\n+++ b/pkg/graph/build.go\n'
                '@@ -1,9 +1,8 @@\n package graph\n func (b *Builder) Subgraph(\n \tchange Change,\n-\tclient Client,\n )'
                ' error {\n-func Same(a int) int {\n+func Same(a int) int { // moved\n')
        test = new_file('pkg/graph/build_test.go', '''
package graph
func TestSubgraph(t *testing.T) { b.Subgraph(change); Same(1) }
''')
        ids = ['example.org/app/pkg/graph::TestSubgraph']
        self.assertEqual(list(self.audit('Plan the change.', code, test, ids, ['Subgraph'])['unstated']), ['signature Subgraph'])
        self.assertEqual(self.audit('`Subgraph` no longer takes a client.', code, test, ids)['unstated'], {})

    def test_java_package_must_be_given(self):
        ids = ['org.acme.ClockTest#testTicks']
        got = self.audit('Add Clock with ticksOf.', JAVA_CODE, JAVA_TEST, ids)
        self.assertEqual((list(got['unstated']), got['reachable']), (['module org.acme.time.fn.Clock'], 0))
        self.assertEqual(self.audit('Add org.acme.time.fn.Clock with ticksOf.', JAVA_CODE, JAVA_TEST, ids)['reachable'], 1)

    def test_python_costs_only_the_test_that_uses_the_name(self):
        ids = ['pkg/tests/test_routing.py::test_plain', 'pkg/tests/test_routing.py::test_keyword[a-b]',
               'pkg/tests/test_routing.py::test_helper']
        got = self.audit('Add process_routing to pkg/routing.py.', PY_CODE, PY_TEST, ids)
        self.assertEqual((list(got['unstated']), got['blocked']), (['callee'], [ids[1]]))

    def test_python_import_outside_the_tests_costs_the_file(self):
        ids = ['pkg/tests/test_routing.py::test_plain', 'pkg/tests/test_routing.py::test_keyword']
        got = self.audit('Add process_routing(callee).', PY_CODE, PY_TEST, ids)
        self.assertEqual((list(got['unstated']), got['reachable']), (['module pkg.routing'], 0))


class Place(unittest.TestCase):
    def test_ids_of_the_different_runners(self):
        files = {'Lib/test/test_math.py': '', 'staging/src/k8s.io/kube-scheduler/framework/signers_test.go': '',
                 'flink/v1.19/src/test/java/org/apache/TestIcebergSink.java': '', 'cpp/src/parquet/schema_test.cc':
                 'TEST_F(TestLogicalTypeOperation, LogicalTypeSortOrder) {'}
        for test, path in (('test.test_math.MathTests.test_gcd', 'Lib/test/test_math.py'),
                           ('k8s.io/kube-scheduler/framework::TestSign', list(files)[1]),
                           (':iceberg-flink:iceberg-flink-1.19::org.apache.TestIcebergSink', list(files)[2]),
                           ('parquet-schema-test::TestLogicalTypeOperation.LogicalTypeSortOrder', list(files)[3])):
            self.assertEqual(unstated_names.place(test, files), [path], test)
        self.assertEqual(unstated_names.place('test.test_json.T.test_x', {'Lib/test/test_math.py': 'x'}), [])


if __name__ == '__main__':
    unittest.main()
