"""The LoLBench port changes how a task runs and nothing else; and the admission runner's checks for such tasks (pull,
scan for the reference commits, grading of the starting code). No Docker, no model."""
import importlib.util
import json
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / ('%s.py' % name))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module          # port_lolbench imports admission_dynamic by name
    spec.loader.exec_module(module)
    return module


admission = load('admission_dynamic')
port = load('port_lolbench')

BASE, MERGE, HEAD = 'a' * 40, 'b' * 40, 'c' * 40
IMAGE = 'smartdub26/lolbench-linux@sha256:' + 'd' * 64
TOML = '''schema_version = "1.3"

[task]
name = "lolbench/demo_1"

[metadata]
project = "demo"
base_commit = "%s"
merge_commit = "%s"

[environment]
docker_image = "smartdub26/lolbench-linux:demo_1-1.0.0"
network_mode = "public"
cpus = 4

[agent]
timeout_sec = 21600.0
user = "agent"
network_mode = "allowlist"
allowed_hosts = ["openrouter.ai", "api.openai.com"]

[verifier]
timeout_sec = 5400.0
user = "root"
environment_mode = "separate"
network_mode = "public"

[verifier.env]
LOLBENCH_SUITE = "union"

[verifier.environment]
docker_image = "smartdub26/lolbench-linux:demo_1-1.0.0"
network_mode = "public"
cpus = 4
''' % (BASE, HEAD)


class PortTests(unittest.TestCase):
    def source(self, tmp):
        src = Path(tmp) / 'demo_1'
        for folder in ('environment/repo/Lib', 'tests/private', 'solution'):
            (src / folder).mkdir(parents=True)
        (src / 'task.toml').write_text(TOML, encoding='utf-8', newline='\n')
        (src / 'instruction.md').write_bytes('Implement the window — all of it.\r\n'.encode('utf-8'))
        (src / 'environment' / 'Dockerfile').write_text('ARG MERGE_COMMIT=%s\nFROM x\n' % MERGE, encoding='utf-8')
        (src / 'environment' / 'repo' / 'Lib' / 'a.py').write_text('x = 1\n', encoding='utf-8')
        (src / 'tests' / 'test.sh').write_bytes(b'#!/bin/sh\nexit 0\n')
        (src / 'tests' / 'private' / 'spec.json').write_text(json.dumps(
            {'base_commit': BASE, 'merge_commit_sha': MERGE, 'pr_head_sha': HEAD}), encoding='utf-8')
        (src / 'solution' / 'solve.sh').write_bytes(b'#!/bin/sh\ncd /workspace/demo\ngit apply x\n')
        return src

    def test_only_the_run_settings_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dest = self.source(tmp), Path(tmp) / 'out' / 'demo_1'
            record = port.port_task(src, dest, IMAGE, 'rev1')
            config = tomllib.loads((dest / 'task.toml').read_text(encoding='utf-8'))
            self.assertEqual(config['environment'], {'docker_image': IMAGE, 'network_mode': 'no-network', 'cpus': 4,
                                                     'workdir': '/workspace/demo'})
            self.assertEqual(config['agent'], {'timeout_sec': 21600.0, 'user': 'agent', 'network_mode': 'no-network'})
            self.assertEqual(config['verifier']['environment'],
                             {'docker_image': IMAGE, 'network_mode': 'no-network', 'cpus': 4})
            self.assertEqual(config['verifier']['env'], {'LOLBENCH_SUITE': 'union'})
            hook, = config['verifier']['collect']
            self.assertEqual(hook['user'], 'agent')
            self.assertEqual(hook['command'],
                             'cd /workspace/demo && { [ -s /logs/artifacts/solution.patch ] || lolbench-submit; }')
            self.assertEqual(config['metadata']['orgbench_port']['forbidden_commits'], [MERGE, HEAD])
            self.assertEqual(record['repository'], '/workspace/demo')
            # what the agent is given and what grades it: byte for byte
            for name in ('instruction.md', 'tests/test.sh', 'tests/private/spec.json', 'solution/solve.sh'):
                self.assertEqual((dest / name).read_bytes(), (src / name).read_bytes(), name)
            self.assertFalse((dest / 'environment' / 'repo').exists())

    def test_the_declared_verifier_network_can_be_kept(self):
        config = tomllib.loads(port.port_toml(TOML, IMAGE, '/workspace/demo', [MERGE], 'rev1', 'public'))
        self.assertEqual(config['verifier']['network_mode'], 'public')
        self.assertEqual(config['verifier']['environment']['network_mode'], 'public')
        self.assertEqual(config['environment']['network_mode'], 'no-network')

    def test_a_solve_script_without_one_repository_is_refused(self):
        with self.assertRaises(ValueError):
            port.repo_folder('#!/bin/sh\ngit apply x\n')


class AdmissionTests(unittest.TestCase):
    def test_scan_looks_for_reference_commits_and_answer_files(self):
        script = admission.scan_script('/workspace/demo', [MERGE])
        self.assertIn('cat-file -e %s' % MERGE, script)
        self.assertIn('/opt/lolbench/private', script)
        for name in ('solution.patch', 'eval_tests*.patch', 'f2p.txt', 'solve.sh'):
            self.assertIn("-name '%s'" % name, script)

    def test_a_reference_commit_in_the_image_is_reported(self):
        out = 'git_commits 12\ngit_tags base\ncommit %s\n' % MERGE
        with mock.patch.object(admission, 'docker', return_value=(0, out, '')):
            self.assertEqual(admission.scan_image('x', '/workspace/demo', [MERGE])['commits'], [MERGE])

    def test_base_state_needs_failing_targets_and_passing_rest(self):
        def run(reward, f2p, p2p):
            return {'reward': reward, 'rewards': {'f2p_pass_rate': f2p, 'p2p_pass_rate': p2p}}
        self.assertTrue(admission.base_state_ok([run(0.0, 0.0, 1.0)]))
        self.assertFalse(admission.base_state_ok([run(0.0, 0.1, 1.0)]))     # a target already passes
        self.assertFalse(admission.base_state_ok([run(0.0, 0.0, 0.98)]))    # an old test fails at the start
        self.assertFalse(admission.base_state_ok([run(0.0, 0.0, 0.0)]))     # nothing was graded
        self.assertFalse(admission.base_state_ok([{'reward': None, 'rewards': {}}]))

    def test_pull_only_when_missing_and_wait_out_the_registry_limit(self):
        run = mock.Mock()
        run.disk_ok.return_value = (True, {'C:/': 300})
        calls = []

        def docker(answers):
            def call(args, timeout):
                calls.append(args[0])
                return answers.pop(0)
            return call
        with mock.patch.object(admission, 'docker', side_effect=docker([(0, 'id', '')])):
            self.assertEqual(admission.ensure_image(run, IMAGE), (False, None))
        limit = (1, '', 'You have reached your unauthenticated pull rate limit.')
        with mock.patch.object(admission, 'docker', side_effect=docker([(1, '', ''), limit, (0, '', '')])), \
                mock.patch.object(admission.time, 'sleep') as sleep:
            self.assertEqual(admission.ensure_image(run, IMAGE), (True, None))
            sleep.assert_called_once_with(900)
        with mock.patch.object(admission, 'docker', side_effect=docker([(1, '', ''), (1, '', 'no such manifest')])):
            self.assertIn('no such manifest', admission.ensure_image(run, IMAGE)[1])
        run.disk_ok.return_value = (False, {'C:/': 100})
        with mock.patch.object(admission, 'docker', side_effect=docker([(1, '', '')])):
            self.assertIn('below floor', admission.ensure_image(run, IMAGE)[1])


if __name__ == '__main__':
    unittest.main()
