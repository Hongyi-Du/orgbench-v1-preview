"""Admission runner checks that need no Docker or model: Harbor's own task check of an admission copy."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / ('%s.py' % name))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


admission = load('admission_dynamic')
port = load('admission_port_network')
probe_agent = load('admission_probe_agent')


class HarborTaskCheckTests(unittest.TestCase):
    def test_task_toml_is_read_as_utf8(self):
        # Terminal-Bench 4.1 task.toml files carry UTF-8 text such as an em dash (bytes E2 80 94). Harbor runs with
        # PYTHONUTF8=1; a check that read them in the Windows locale (GBK here) refused three valid tasks on
        # 2026-12-02 ("'gbk' codec can't decode byte 0x94").
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp) / 'task'
            (task / 'environment').mkdir(parents=True)
            (task / 'tests').mkdir()
            (task / 'environment' / 'Dockerfile').write_text('FROM alpine:3.20\n', encoding='utf-8')
            (task / 'tests' / 'test.sh').write_text('#!/bin/sh\necho 1 > /logs/verifier/reward.txt\n',
                                                    encoding='utf-8')
            (task / 'instruction.md').write_text('Do nothing.\n', encoding='utf-8')
            (task / 'task.toml').write_bytes(
                'schema_version = "1.2"\n\n[task]\nname = "orgbench/admission-utf8"\n'
                'description = "an engineering drafting image — the only spec"\n'.encode('utf-8'))
            self.assertIn(b'\xe2\x80\x94', (task / 'task.toml').read_bytes())
            self.assertEqual(admission.harbor_task_check(task), (True, None))


class ProbeTests(unittest.TestCase):
    def test_probe_outcome_reads_the_agent_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            trial = Path(tmp)
            self.assertEqual(admission.probe_outcome(trial), 'missing')
            self.assertEqual(admission.probe_outcome(None), 'missing')
            (trial / 'agent').mkdir()
            log = trial / 'agent' / 'network-probe.txt'
            for text, outcome in (('stdout:\nprobe offline python3 curl\n', 'offline'),
                                  ('stdout:\nprobe online curl\n', 'online'),
                                  ('stdout:\nprobe none\n', 'none'),
                                  ('stdout:\n\nstderr:\nsh: timeout\n', 'missing')):
                log.write_text(text, encoding='utf-8')
                self.assertEqual(admission.probe_outcome(trial), outcome)

    def test_probe_agent_fetches_both_pages_and_is_the_runner_agent(self):
        self.assertEqual(admission.PROBE_AGENT, 'admission_probe_agent:NetworkProbeAgent')
        self.assertTrue(hasattr(probe_agent, 'NetworkProbeAgent'))
        for url in probe_agent.URLS:
            self.assertIn(url, probe_agent.PROBE)
        self.assertIn('wget -q -t 1 -T 10', probe_agent.PROBE)
        # node only counts when it has fetch (2026-12-02: nextjs-performance's agent image has no python3/curl/wget)
        self.assertIn("typeof fetch === 'function'", probe_agent.PROBE)
        self.assertIn('AbortSignal.timeout(10000)', probe_agent.PROBE)


OWN = 'Our-Intake'
OWN_MOUNT = r'D:\runs\our-intake\admission-02\jobs\j\dsl-2.1.0-roadmap__AbC\agent'
OTHER_MOUNT = ('D:/runs/another-group/cells/P1/runs/rat-0.28.0-roadmap/'
               'harbor/a000-rat-0.28.0-roadmap/rat-0.28.0-roadmap__Dy9B4ap/agent')


def fake_docker(ps_rows, inspect_rows, ps_code=0, inspect_code=0, calls=None):
    """A docker CLI for the wait: ps_rows are 'ID|compose project' ('ID|' = no project), inspect_rows the
    'project|mount;mount;' lines docker inspect prints (one per container)."""
    def run(args, timeout):
        if calls is not None:
            calls.append(list(args))
        if args[:2] == ['ps', '-q']:
            return ps_code, '\n'.join(row.split('|')[0] for row in ps_rows), ''
        if args[0] == 'ps':
            return ps_code, '\n'.join(ps_rows), ''
        if args[0] == 'inspect':
            return inspect_code, '\n'.join(inspect_rows), ''
        raise AssertionError('unexpected docker call %s' % args)
    return run


# 2026-12-08: an admission waited 30 min for `docker ps -q` to come back empty and stopped with no task run, because
# two containers of other work and another group's Harbor trials were running.
SEEN_AT_STOP = ['p1|', 'p2|', 'r1|rat-0-28-0-roadmap__dy9b4ap__env', 'r2|rat-0-28-0-roadmap__dy9b4ap__env']
SEEN_MOUNTS = ['rat-0-28-0-roadmap__dy9b4ap__env|%s;' % OTHER_MOUNT, 'rat-0-28-0-roadmap__dy9b4ap__env|']


class AlongsideWaitTests(unittest.TestCase):
    def test_other_containers_and_other_groups_trials_do_not_block(self):
        blocking, alongside = admission.blocking_containers([OWN], fake_docker(SEEN_AT_STOP, SEEN_MOUNTS))
        self.assertEqual(blocking, [])
        self.assertEqual(alongside, ['rat-0-28-0-roadmap__dy9b4ap__env'])

    def test_own_trial_blocks_whatever_the_case_or_slashes(self):
        rows = ['d1|dsl-2-1-0-roadmap__abc__env', 'd2|dsl-2-1-0-roadmap__abc__env'] + SEEN_AT_STOP
        mounts = ['dsl-2-1-0-roadmap__abc__env|%s;' % OWN_MOUNT, 'dsl-2-1-0-roadmap__abc__env|'] + SEEN_MOUNTS
        blocking, alongside = admission.blocking_containers([OWN.upper()], fake_docker(rows, mounts))
        self.assertEqual(blocking, ['dsl-2-1-0-roadmap__abc__env'])
        self.assertEqual(alongside, ['rat-0-28-0-roadmap__dy9b4ap__env'])

    def test_unreadable_mounts_block_every_trial_and_a_silent_docker_is_none(self):
        self.assertEqual(admission.blocking_containers([OWN], fake_docker(SEEN_AT_STOP, [], inspect_code=1)),
                         (['rat-0-28-0-roadmap__dy9b4ap__env'], []))
        self.assertEqual(admission.blocking_containers([OWN], fake_docker([], [], ps_code=1)), (None, []))
        self.assertEqual(admission.blocking_containers([OWN], fake_docker(['p1|', 'p2|'], [])), ([], []))

    def test_without_own_folder_every_container_blocks_as_before(self):
        calls = []
        self.assertEqual(admission.blocking_containers([], fake_docker(['p1|'], [], calls=calls)), (['p1'], []))
        self.assertEqual(calls, [['ps', '-q']])
        self.assertEqual(admission.blocking_containers([], fake_docker([], [])), ([], []))
        self.assertEqual(admission.blocking_containers([], fake_docker([], [], ps_code=1)), (None, []))

    def test_main_starts_beside_other_trials_and_records_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            static = Path(tmp) / 'static.jsonl'
            static.write_text(json.dumps({'source': 'RoadmapBench', 'task': 'dsl-x',
                                          'task_dir': (Path(tmp) / 'absent').as_posix()}) + '\n', encoding='utf-8')
            out = Path(tmp) / 'out'
            with mock.patch.object(admission, 'docker', fake_docker(SEEN_AT_STOP, SEEN_MOUNTS)), \
                    mock.patch.object(admission.time, 'sleep', side_effect=AssertionError('waited')):
                code = admission.main(['admission_dynamic.py', str(static), str(out), '--tasks', 'RoadmapBench:dsl-x',
                                       '--floor-gib', '0', '--own-folder', OWN])
            self.assertEqual(code, 0)
            record = json.loads((out / 'admission-dynamic.jsonl').read_text(encoding='utf-8').splitlines()[0])
            self.assertEqual(record['alongside'], ['rat-0-28-0-roadmap__dy9b4ap__env'])
            self.assertTrue(record['error'].startswith('task folder not found'))


class PortNetworkTests(unittest.TestCase):
    def test_services_join_one_internal_network(self):
        # freight-dispatch-shift's shape: main reaches event-feed by name; event-feed exposes a port
        doc = {'services': {'main': {'image': 'm', 'environment': ['DISPATCH_EVENT_API_URL=http://event-feed:8080']},
                            'event-feed': {'image': 'e', 'expose': ['8080']}}}
        ported, changes = port.port_compose(doc)
        self.assertEqual(ported['services']['main']['networks'], [port.NETWORK])
        self.assertEqual(ported['services']['event-feed']['networks'], [port.NETWORK])
        self.assertEqual(ported['services']['event-feed']['expose'], ['8080'])
        self.assertEqual(ported['networks'], {port.NETWORK: {'internal': True}})
        self.assertNotIn('networks', doc['services']['main'])   # the input is not changed
        self.assertIn('service event-feed joins %s' % port.NETWORK, changes)

    def test_shared_namespace_kept_and_main_added(self):
        # nextjs-performance's shape: main shares warehouse-api's namespace
        doc = {'services': {'main': {'network_mode': 'service:warehouse-api'}, 'warehouse-api': {'expose': ['4100']}}}
        ported, _ = port.port_compose(doc)
        self.assertEqual(ported['services']['main'], {'network_mode': 'service:warehouse-api'})
        self.assertEqual(ported['services']['warehouse-api']['networks'], [port.NETWORK])
        ported, changes = port.port_compose({'services': {'db': {'image': 'd'}}})
        self.assertEqual(ported['services']['main'], {'networks': [port.NETWORK]})
        self.assertIn('main added', changes)

    def test_own_networks_made_internal_and_open_modes_refused(self):
        ported, _ = port.port_compose({'services': {'main': {'networks': ['back']}, 'db': {'networks': ['back']}},
                                       'networks': {'back': {'driver': 'bridge'}}})
        self.assertEqual(ported['networks']['back'], {'driver': 'bridge', 'internal': True})
        self.assertEqual(ported['services']['db']['networks'], ['back'])
        for doc in ({'services': {'main': {'network_mode': 'host'}}},
                    {'services': {'main': {'network_mode': 'bridge'}}},
                    {'services': {'main': {}}, 'networks': {'shared': {'external': True}}},
                    {'services': {'main': {}}, 'networks': {port.NETWORK: {}}},
                    {'version': '3'}):
            with self.assertRaises(ValueError):
                port.port_compose(doc)


if __name__ == '__main__':
    unittest.main()
