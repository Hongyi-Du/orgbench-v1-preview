import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import program_report as report  # noqa: E402


def write_tool(path, size=10):
    return {'tool': 'write_file', 'command': 'mkdir -p -- "$(dirname -- %s)" && cat > %s && echo "wrote %d bytes to %s"' % (
        path, path, size, path)}


class ProgramReport(unittest.TestCase):
    def test_written_files(self):
        self.assertEqual(report.written_files(write_tool('src/main.rs')), ['src/main.rs'])
        self.assertEqual(report.written_files(write_tool('/workspace/src/main.rs')), ['src/main.rs'])
        self.assertEqual(report.written_files(write_tool('/orgbench/team/plan.md')), [])
        self.assertEqual(report.written_files(write_tool('/workspace/.agy-home-r4/.gemini/brain/notes.md')), [])
        for command, expected in (
                ("cat << 'EOF' > src/summary.rs\nfn a() {}\nEOF", ['src/summary.rs']),
                ("cat > src/a.go <<'EOF'\npackage a\nEOF", ['src/a.go']),
                ('sed -i "s/a/b/" src/lib.rs && cargo build', ['src/lib.rs']),
                ('printf "x" >> /workspace/Cargo.toml', ['Cargo.toml']),
                ('cargo test > /tmp/out.txt 2>&1; cat /tmp/out.txt', []),
                ("cat > src/page.rs << 'EOF'\nlet t = \"<b>HI</b>\";\nEOF", ['src/page.rs']),
                ("echo '<b>HI</b>' > out/a.html", ['out/a.html']), ('printf "all:\\n" > Makefile', ['Makefile']),
                # a try-out in a folder of its own is no write to the team's tree (pb-tool-00: 60 of 65 were such)
                ("mkdir -p /tmp/t/src && cd /tmp/t && cat > src/SUMMARY.md <<'EOF'\n# S\nEOF\ncat > book.toml <<EOF\nx\nEOF", []),
                ("cd /tmp/t && echo a > a.md; cd /workspace && echo b > src/b.rs", ['src/b.rs']),
                ("(cd src && echo a > a.rs)", ['src/a.rs']), ("cd src/render && cat > ../lib.rs <<EOF\nx\nEOF", ['src/lib.rs']),
                ('cd "$T" && echo a > a.md', []), ("cd /workspace && sed -i 's/a/b/' src/a.rs", ['src/a.rs']),
                # what stands inside a file that is being written is no command
                ("cat > run.sh <<'EOF'\ncd /tmp/x\necho a > src/not.rs\nEOF\necho b > src/yes.rs", ['run.sh', 'src/yes.rs']),
                ("cat <<'EOF' > src/a.rs\ncd /tmp\nEOF", ['src/a.rs']),
                # edits by a small Python program
                ('python3 -c \'\np = "src/main.rs"\ns = open(p).read()\nopen(p, "w").write(s.replace("a", "b"))\n\'', ['src/main.rs']),
                ('python3 -c \'\nwith open("src/cmd/init.rs", "w") as f:\n    f.write("x")\n\' && cargo check', ['src/cmd/init.rs']),
                ('python3 -c \'\nfor p in ["src/a.rs", "src/b.rs"]:\n    s = open(p).read()\n    open(p, "w").write(s)\n\'', ['src/a.rs', 'src/b.rs']),
                ("python3 <<'EOF'\nfrom pathlib import Path\np = Path('src/c.rs')\np.write_text(p.read_text())\nEOF", ['src/c.rs']),
                ('python3 -c \'print(open("src/a.rs").read())\'', []), ('cd /tmp/t && python3 -c \'open("a.md", "w").write("x")\'', []),
                ('python3 -c \'p = "/orgbench/team/plan.md"; open(p, "a").write("x")\'', []),
                ("echo 'fn f() -> i32'", []), ("echo 'x => y'", []), ("echo '<p>HI</p>'", []),
                ('cat src/lib.rs | head -5', []), ('echo a > /dev/null', [])):
            with self.subTest(command=command):
                self.assertEqual(report.written_files({'tool': 'run', 'command': command}), expected)

    def test_member_work(self):
        rows = [dict(write_tool('src/a.rs'), at=100.0, member='r1', return_code=0),
                dict(write_tool('src/a.rs'), at=160.0, member='r2', return_code=0),
                dict(write_tool('src/b.rs'), at=220.0, member='r2', return_code=1)]
        rows += [{'tool': 'run', 'command': 'cargo test', 'at': 700.0 + 60 * n, 'member': 'r1', 'return_code': 0} for n in range(3)]
        work = report.member_work(rows)
        self.assertEqual((work['r1']['commands'], work['r1']['writes'], work['r1']['last_write_minute']), (4, 1, 0.0))
        self.assertEqual((work['r1']['same_last_command'], work['r1']['busy_minutes']), (3, 4))
        self.assertEqual((work['r2']['files'], work['r2']['last_write_minute']), (['src/a.rs'], 1.0))
        self.assertEqual(work['r1']['commands_per_10_minutes'], {'0': 1, '10': 3})

    def test_writes_over_another_members_file(self):
        rows = [dict(write_tool('src/a.rs'), at=0.0, member='r1', return_code=0),
                dict(write_tool('src/a.rs'), at=10.0, member='r1', return_code=0),
                dict(write_tool('src/a.rs'), at=20.0, member='r2', return_code=0),
                dict(write_tool('src/b.rs'), at=30.0, member='r2', return_code=0),
                dict(write_tool('/orgbench/team/plan.md'), at=40.0, member='r1', return_code=0),
                dict(write_tool('src/b.rs'), at=650.0, member='r3', return_code=0),
                dict(write_tool('src/a.rs'), at=660.0, member='r1', return_code=1)]
        self.assertEqual(report.cross_writes(rows), {'0': 1, '10': 1})

    def test_usage_is_added_up_from_the_steps(self):
        step = {'type': 'assistant', 'message': {'id': 'm1', 'model': 'gemini-4-hydrogen-high', 'usage': {
            'input_tokens': 1000000, 'output_tokens': 100000, 'cache_read_input_tokens': 2000000}}}
        total = {'type': 'result', 'usage': {'input_tokens': 9000000, 'output_tokens': 900000}}
        with tempfile.TemporaryDirectory() as folder:
            member = Path(folder) / 'r1'
            member.mkdir()
            events = [{'type': 'system', 'subtype': 'init'}, step, step, total, {'type': 'system', 'subtype': 'init'},
                      dict(step, message=dict(step['message'], id='m2')), total]
            (member / 'stream.jsonl').write_text('\n'.join(map(json.dumps, events)) + '\n', encoding='utf-8')
            tokens, price, launches = report.usage_of(Path(folder))
        self.assertEqual((tokens['input'], tokens['output'], tokens['cached']), (2000000, 200000, 4000000))
        self.assertEqual((price, launches), (4.8, {'r1': 2}))

    def test_only_the_tests_that_count(self):
        listed = {'groups': {'g1': {'tests': ['a', 'b', 'c'], 'ignored': ['c']}, 'g2': {'tests': ['a'], 'ignored': []}}}
        status = report.statuses({'g1': {'a': 'passed', 'c': 'passed'}, 'g2': {'a': 'failure'}}, listed)
        self.assertEqual(status, {('g1', 'a'): True, ('g1', 'b'): False, ('g2', 'a'): False})
        self.assertEqual(report.part_shares(status, {'a': 1, 'b': 0}, 2), {0: [0, 1], 1: [1, 2]})

    def test_pairs(self):
        rows = [{'run': 'x', 'task': 't'}, {'run': 'y', 'task': 't'}, {'run': 'z', 'task': 'other'}]
        status = {'x': {1: True, 2: True, 3: False, 4: False}, 'y': {1: True, 2: False, 3: True, 4: False}, 'z': {1: True}}
        self.assertEqual(report.pairs(rows, status), [{'task': 't', 'first': 'x', 'second': 'y', 'only_first': 1,
                                                       'only_second': 1, 'both': 1, 'neither': 1}])


if __name__ == '__main__':
    unittest.main()
