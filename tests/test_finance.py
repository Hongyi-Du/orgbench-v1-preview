"""orgbench_preview.finance and members.StreamTally: budgets, the meter's arithmetic, and token counting from member
streams, including launches stopped before their result event."""
import json
import tempfile
import unittest
from pathlib import Path

from orgbench_preview import finance
from orgbench_preview.members import StreamTally, stream_usage

MB = 2 ** 20


def sample(memory_mb, cpu_sec, disk_mb=-1, inactive_mb=0, peak_mb=-1, gpu=0):
    return {'memory_bytes': memory_mb * MB, 'memory_peak_bytes': peak_mb * MB if peak_mb >= 0 else -1,
            'inactive_file_bytes': inactive_mb * MB, 'cpu_usec': cpu_sec * 1e6,
            'disk_kb': disk_mb * 1024 if disk_mb >= 0 else -1, 'gpu_util': gpu}


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class BudgetTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(finance.parse_budget('memory_mb=2048, cpu_sec=1800;tokens=5e6'),
                         {'memory_mb': 2048.0, 'cpu_sec': 1800.0, 'tokens': 5e6})
        self.assertEqual(finance.parse_budget(''), {})
        self.assertEqual(finance.parse_budget('none'), {})
        for bad in ('memory=1', 'cpu_sec=-1', 'tokens', 'disk_mb=lots'):
            with self.assertRaises(ValueError, msg=bad):
                finance.parse_budget(bad)

    def test_verdict_and_prompt_text(self):
        result = finance.verdict({'memory_mb': 100, 'tokens': 10}, {'memory_mb': 100.0, 'tokens': 11.0})
        self.assertEqual((result['within_budget'], result['over']), (False, ['tokens']))
        self.assertTrue(result['items']['memory_mb']['within'])          # exactly at the line is within
        text = finance.budget_text({'memory_mb': 2048, 'tokens': 5e6})
        self.assertIn('peak memory of the task environment (MB, working set): 2,048', text)
        self.assertIn('`usage` tool', text)
        self.assertEqual(finance.budget_text({}), '')

    def test_lines_the_machine_makes_meaningless(self):
        notes = finance.machine_notes({'memory_mb': 1024, 'cpu_sec': 600, 'tokens': 5}, 'toy', 1, 1024, 600)
        self.assertEqual(len(notes), 2)
        self.assertEqual(finance.machine_notes({'memory_mb': 512, 'cpu_sec': 300}, 'toy', 1, 1024, 600), [])
        self.assertEqual(finance.machine_notes({'memory_mb': 512}, 'toy', None, None, 600), [])

    def test_meter_dirs_follow_the_workdir(self):
        self.assertEqual(finance.meter_dirs('/app'), ['/app', '/tmp', '/orgbench', '/home', '/root'])
        self.assertEqual(finance.meter_dirs('/root/work'), ['/root/work', '/tmp', '/orgbench', '/home', '/root'])
        self.assertIn('disk=-1', finance.meter_script(['/app'], disk=False))
        self.assertIn('du -sk "/app/"', finance.meter_script(['/app']))


class MeterTest(unittest.TestCase):
    def test_working_set_cpu_and_disk_growth(self):
        clock = Clock()
        with tempfile.TemporaryDirectory() as tmp:
            meter = finance.Meter({'memory_mb': 500, 'cpu_sec': 60, 'disk_mb': 10}, 10, Path(tmp) / 'u.jsonl',
                                  clock=clock)
            meter.add(sample(300, 50, disk_mb=100, inactive_mb=200))        # baselines: cpu 50 s, disk 100 MB
            clock.now += 10
            meter.add(sample(900, 80, inactive_mb=300, peak_mb=1200))       # no disk figure on this sample
            clock.now += 10
            meter.add(sample(400, 130, disk_mb=125, inactive_mb=100))
            clock.now += 10
            snap = meter.add(sample(350, 140, disk_mb=104), {'total_tokens': 1234, 'estimated_tokens': 34,
                                                             'unfinished_launches': 1})
            lines = (Path(tmp) / 'u.jsonl').read_text(encoding='utf-8').splitlines()
        self.assertEqual(snap['used']['memory_mb'], 600.0)       # 900 - 300 inactive file cache
        self.assertEqual(snap['used']['cpu_sec'], 90.0)          # 140 - 50
        self.assertEqual(snap['used']['disk_mb'], 25.0)          # the peak growth, not the last
        self.assertEqual(snap['used']['tokens'], 1234.0)
        self.assertEqual(snap['verdict']['over'], ['memory_mb', 'cpu_sec', 'disk_mb'])
        self.assertEqual(snap['extra']['memory_peak_raw_mb'], 1200.0)
        self.assertEqual(len(lines), 4)
        text = meter.text()
        self.assertIn('memory_mb: 600 of 500 (120% of budget)', text)
        self.assertIn('an estimate of 34', text)

    def test_failed_samples_and_missing_cgroup(self):
        meter = finance.Meter({}, 10, clock=Clock())
        meter.add(None)
        meter.add(sample(-1, -1, disk_mb=5))
        self.assertEqual(meter.extra['failed_samples'], 1)
        self.assertEqual(meter.extra['cgroup'], 'missing')
        self.assertIn('not available', meter.text())

    def test_parse_sample(self):
        parsed = finance.parse_sample('noise\norgbench-meter 1048576 -1 0 5000000 2048 0\n')
        self.assertEqual((parsed['memory_bytes'], parsed['cpu_usec'], parsed['disk_kb']), (1048576, 5e6, 2048))
        self.assertIsNone(finance.parse_sample('orgbench-meter x y'))
        self.assertIsNone(finance.parse_sample(''))


def event(kind, **fields):
    return json.dumps(dict(type=kind, **fields)) + '\n'


def assistant(mid, **usage):
    return event('assistant', message={'id': mid, 'usage': usage, 'content': []})


class StreamTallyTest(unittest.TestCase):
    def test_finished_and_stopped_launches(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'stream.jsonl'
            path.write_text(
                event('system', subtype='init', session_id='s') +
                assistant('m1', input_tokens=100, cache_read_input_tokens=1000) +
                assistant('m1', input_tokens=100, cache_read_input_tokens=1000) +     # same message, again
                event('result', usage={'input_tokens': 120, 'output_tokens': 30, 'cache_read_input_tokens': 1000,
                                       'cache_creation_input_tokens': 50}, session_id='s', total_cost_usd=0.5) +
                event('system', subtype='init', session_id='s') +                    # a continuation, then stopped
                assistant('m2', input_tokens=10, cache_read_input_tokens=2000) +
                assistant('m3', input_tokens=5, cache_creation_input_tokens=7),
                encoding='utf-8')
            tally = StreamTally([path])
            first = tally.update()
            with path.open('a', encoding='utf-8') as handle:      # a partial line is kept until it is complete
                handle.write(assistant('m4', input_tokens=1000)[:-10])
            self.assertEqual(tally.update()['total_tokens'], first['total_tokens'])
            with path.open('a', encoding='utf-8') as handle:
                handle.write(assistant('m4', input_tokens=1000)[-10:])
            later = tally.update()
            usage = stream_usage([path])
        self.assertEqual(first['total_tokens'], 1200 + 2010 + 12)
        self.assertEqual((first['estimated_tokens'], first['unfinished_launches'], first['results']), (2022, 1, 1))
        self.assertEqual(later['total_tokens'], first['total_tokens'] + 1000)
        self.assertEqual(usage['total_tokens'], later['total_tokens'])
        self.assertEqual(usage['input_tokens'], 120 + 10 + 5 + 1000)
        self.assertEqual((usage['estimated_tokens'], usage['unfinished_launches']), (3022, 1))
        self.assertEqual(usage['cost_usd_list_estimate'], 0.5)

    def test_a_launch_without_result_followed_by_another(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'stream.jsonl'
            path.write_text(event('system', subtype='init') + assistant('a', input_tokens=7) +
                            event('system', subtype='init') + assistant('b', input_tokens=3) +
                            event('result', usage={'input_tokens': 4}), encoding='utf-8')
            totals = StreamTally([path]).update()
        self.assertEqual((totals['total_tokens'], totals['estimated_tokens'], totals['unfinished_launches']),
                         (11, 7, 1))


if __name__ == '__main__':
    unittest.main()
