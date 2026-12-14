"""SWE-Marathon port (scripts/port_swe_marathon.py, scripts/swe_marathon_reward.py), without containers."""
import json
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import port_swe_marathon as port  # noqa: E402
import swe_marathon_reward as reward  # noqa: E402

TOML = '''version = "1.0"
[task]
name = "abundant/x"
[metadata]
difficulty = "hard"
[verifier]
network_mode = "no-network"
timeout_sec = 1800.0
[agent]
network_mode = "allowlist"
timeout_sec = 36000.0
[environment]
build_timeout_sec = 1800.0
cpus = 4
memory_mb = 16384
network_mode = "public"
[[grader.restore_paths]]
from = "a"
'''


class Port(unittest.TestCase):
    def test_statement_gets_our_limit_in_its_one_sentence(self):
        text = 'Do it.\n\nYou have 10 hours. Run `bash /app/timer.sh` to check.\n'
        self.assertEqual(port.statement(text, 90), 'Do it.\n\nYou have 90 minutes. Run `bash /app/timer.sh` to check.\n')
        for wrong in ('Do it.\n', text + text):
            with self.assertRaises(ValueError):
                port.statement(wrong, 90)

    def test_task_toml(self):
        got = tomllib.loads(port.task_toml(TOML, 'orgbench/x:1', '/app', 8, 32768, 60, 'abc'))
        env = got['environment']
        self.assertEqual((env['docker_image'], env['workdir'], env['network_mode'], env['cpus'], env['memory_mb']),
                         ('orgbench/x:1', '/app', 'no-network', 8, 32768))
        self.assertEqual((got['agent']['network_mode'], got['verifier']['network_mode']), ('no-network', 'no-network'))
        self.assertEqual(got['metadata']['orgbench_port']['repository'], '/app')
        self.assertEqual(got['metadata']['difficulty'], 'hard')
        with_hosts = TOML.replace('network_mode = "allowlist"', 'network_mode = "allowlist"\nallowed_hosts = ["crates.io"]')
        got = tomllib.loads(port.task_toml(with_hosts, 'orgbench/x:1', '/app', 8, 8192, 60, 'abc'))
        self.assertEqual(got['environment']['memory_mb'], 16384)            # never less than the task asks for
        self.assertEqual((got['agent']['network_mode'], got['agent']['allowed_hosts']), ('allowlist', ['crates.io']))

    def test_start_layer_commits_the_start_state_and_sets_the_timer(self):
        self.assertEqual(port.work_folder('FROM a\nWORKDIR /reference\nRUN x\nWORKDIR /app/rj\n'), '/app/rj')
        text = port.start_dockerfile('base:1', '/app', 60)
        self.assertTrue(text.startswith('FROM base:1\n'))
        self.assertIn('TIMEOUT_SEC=3600', text)
        self.assertIn(r"printf '%s\n' target/ node_modules/", text)
        self.assertIn('>> .git/info/exclude', text)
        self.assertNotIn('.gitignore', text)

    def test_hash_follows_names_and_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / 'a').write_bytes(b'1')
            first = port.content_hash(Path(folder))
            (Path(folder) / 'a').write_bytes(b'2')
            second = port.content_hash(Path(folder))
            (Path(folder) / 'a').rename(Path(folder) / 'b')
            self.assertEqual(len({first, second, port.content_hash(Path(folder))}), 3)

    def test_names_of_the_tests_from_each_kind_of_log(self):
        with tempfile.TemporaryDirectory() as folder:
            logs, tests = Path(folder) / 'v', Path(folder) / 't'
            logs.mkdir()
            tests.mkdir()
            (tests / 'filter.json').write_text(json.dumps({'routes': ['a', 'b'], 'prod': {'x': ['c']}}), encoding='utf-8')
            self.assertEqual(port.test_names(logs, tests), {'routes': ['routes: a', 'routes: b'], 'prod': ['prod: c']})
            (logs / 'pages_ctrf.json').write_text(json.dumps({'results': {'tests': [
                {'name': 'f.py::one', 'status': 'passed'}, {'name': 'f.py::two', 'status': 'failed'}]}}), encoding='utf-8')
            self.assertEqual(port.test_names(logs, tests), {'pages': ['f.py::one']})
            (logs / 'test_output.log').write_text(
                '     Running unittests src/lib.rs (target/debug/deps/x-1)\ntest inner ... ok\n'
                '     Running tests/pod_test.rs (target/debug/deps/pod_test-1)\ntest create ... ok\ntest gone ... FAILED\n'
                'test commands::apply::tests::inner ... ok\n'
                '     Running tests/parity/main.rs (target/debug/deps/parity-1)\ntest sif::tri ... ok\n', encoding='utf-8')
            self.assertEqual(port.test_names(logs, tests), {'pod_test': ['pod_test::create'], 'parity': ['parity::sif::tri']})


class Reward(unittest.TestCase):
    def test_share_and_counts_of_the_six_graders(self):
        # metrics.json as the graders wrote them on 2026-12-12 (reference solution and empty attempt)
        for metrics, resolved, want in (
                ({'partial_score': 1.0, 'passed': 1407, 'failed': 0, 'min_passed_for_reward': 1407, 'reward': 1}, 1,
                 (1.0, 1.0, 1.0, 1407, 1407)),
                ({'partial_score': 0.0, 'passed': 0, 'failed': 0, 'min_passed_for_reward': 1407, 'phase': 'build_failed'}, 0,
                 (0.0, 0.0, 0.0, 1407, 0)),
                ({'partial_score': 0.0612745, 'passed': 25, 'failed': 383, 'reward': 0}, 0, (0.061275, 0.0, 1.0, 408, 25)),
                ({'partial_score': 1.0, 'new_passed': 372, 'new_total': 372, 'regression_passed': 3, 'regression_total': 3,
                  'reward': 1.0}, 1, (1.0, 1.0, 1.0, 375, 375)),
                ({'partial_score': 0.5, 'tests_passed': 130, 'tests_total': 260, 'gates_passed': 3, 'health': True}, 0,
                 (0.5, 0.0, 1.0, 260, 130)),
                ({'partial_score': 1.0, 'total_passed': 43, 'total_tests': 43}, 1, (1.0, 1.0, 1.0, 43, 43)),
                ({'partial_score': 0.0, 'passed': 1931, 'total': 31767, 'reward': 0.0}, 0, (0.0, 0.0, 1.0, 31767, 1931)),
                ({}, 0, (0.0, 0.0, 0.0, 0, 0))):
            got = reward.reward(metrics, resolved)
            self.assertEqual((got['pass_rate'], got['resolved'], got['compiled'], got['tests'], got['passed']), want)
            self.assertEqual(got['reward'], got['pass_rate'])

    def test_files(self):
        with tempfile.TemporaryDirectory() as folder:
            logs = Path(folder)
            reward.main(logs)
            self.assertEqual(json.loads((logs / 'reward.json').read_text())['reward'], 0.0)
            (logs / 'metrics.json').write_text('{"partial_score": 1.0, "total_passed": 43, "total_tests": 43}')
            (logs / 'reward.txt').write_text('1\n')
            reward.main(logs)
            self.assertEqual(json.loads((logs / 'reward.json').read_text())['resolved'], 1.0)


if __name__ == '__main__':
    unittest.main()
