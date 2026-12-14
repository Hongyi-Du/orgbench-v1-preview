"""done_owner and snapshot_every_sec: offline checks (no Harbor run). The agent module needs Harbor installed, so run
with the Python that has Harbor (python -m unittest tests.test_done_owner);
without Harbor the test is skipped."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from orgbench_preview import modes
from orgbench_preview.members import COMPACT_OFF_ENV, CONTEXT_ENDINGS, launch_ending, stream_usage

HARBOR = importlib.util.find_spec('harbor') is not None
if HARBOR:
    from orgbench_preview.agents.org import (DONE_FILE, KEEP_GOING_TEXT, OTHER_TEXT, OWNER_RECHECK_TEXT, OWNER_TEXT,
                                             RESTART_TEXT, SOLO_DONE_TEXT, OrgAgent, OrgAgentOptions,
                                             keep_going_text)


class LaunchEndingTest(unittest.TestCase):
    """members.launch_ending: how one launch in a member's stream file ended (no Harbor needed)."""

    def test_the_launch_after_the_offset(self):
        first = [{'type': 'system', 'subtype': 'init'},
                 {'type': 'result', 'is_error': False, 'terminal_reason': 'completed', 'result': 'done'}]
        second = [{'type': 'system', 'subtype': 'init'},
                  {'type': 'result', 'is_error': True, 'terminal_reason': 'blocking_limit',
                   'result': 'Prompt is too long'}]
        with tempfile.TemporaryDirectory() as folder:
            stream = Path(folder) / 'stream.jsonl'
            stream.write_bytes(''.join(json.dumps(e) + '\n' for e in first).encode('utf-8'))
            offset = stream.stat().st_size
            with stream.open('ab') as handle:
                handle.write(''.join(json.dumps(e) + '\n' for e in second).encode('utf-8'))
            self.assertEqual(launch_ending(stream, 0)['terminal_reason'], 'blocking_limit')   # last one wins
            ending = launch_ending(stream, offset)
            self.assertTrue(ending['is_error'])
            self.assertIn(ending['terminal_reason'], CONTEXT_ENDINGS)
            self.assertEqual(launch_ending(stream, stream.stat().st_size), None)   # nothing after the end
            self.assertEqual(launch_ending(Path(folder) / 'missing.jsonl'), None)

    def test_a_launch_without_a_result_line(self):
        with tempfile.TemporaryDirectory() as folder:
            stream = Path(folder) / 'stream.jsonl'
            stream.write_bytes(b'{"type": "system", "subtype": "init"}\nnot json\n{"type": "assistant", "result": 1}\n')
            self.assertIsNone(launch_ending(stream, 0))

    def test_cost_counts_a_launch_stopped_at_the_limit(self):
        """A member that works to the limit prints no result: its tokens were counted but its cost was not (the
        2026-11-27 team arm reported $30.99 without its busiest member)."""
        finished = [{'type': 'system', 'subtype': 'init', 'session_id': 's1'},
                    {'type': 'assistant', 'message': {'id': 'm1', 'model': 'claude-opus-5-5',
                                                      'usage': {'input_tokens': 10}}},
                    {'type': 'result', 'session_id': 's1', 'total_cost_usd': 1.0, 'is_error': False,
                     'usage': {'input_tokens': 10}}]
        stopped = [{'type': 'system', 'subtype': 'init', 'session_id': 's2'},
                   {'type': 'assistant', 'message': {'id': 'm2', 'model': 'claude-opus-5-5', 'usage': {
                       'input_tokens': 1000, 'output_tokens': 0, 'cache_read_input_tokens': 1_000_000,
                       'cache_creation_input_tokens': 100_000}}}]
        with tempfile.TemporaryDirectory() as folder:
            a, b = Path(folder) / 'a.jsonl', Path(folder) / 'b.jsonl'
            a.write_text(''.join(json.dumps(e) + '\n' for e in finished), encoding='utf-8')
            b.write_text(''.join(json.dumps(e) + '\n' for e in stopped), encoding='utf-8')
            usage = stream_usage([a, b])
        self.assertEqual(usage['cost_usd_cli'], 1.0)
        self.assertAlmostEqual(usage['cost_usd_unfinished_estimate'], 0.001 * 4 + 1.0 * 0.2 + 0.1 * 5, places=4)
        self.assertAlmostEqual(usage['cost_usd_list_estimate'], 1.0 + 0.704, places=4)

    def test_route_errors_are_not_the_members(self):
        """2026-11-27: the user-settings route answered 503 from 07:37Z; each launch then ended api_error after ~190 s
        of CLI retries and the outage used up every member's error relaunches."""
        from orgbench_preview.members import route_error
        outage = {'is_error': True, 'terminal_reason': 'api_error', 'subtype': 'success',
                  'result': 'API Error: 503 上游服务暂时不可用，请稍'
                            '后重试 (request id: 2026112707). This is a server-side issue'}
        self.assertTrue(route_error(outage))
        self.assertTrue(route_error(dict(outage, result='API Error: 529 Overloaded')))
        self.assertFalse(route_error(dict(outage, result='API Error: 400 invalid_request_error')))
        self.assertFalse(route_error(dict(outage, is_error=False)))
        self.assertFalse(route_error({'is_error': True, 'terminal_reason': 'blocking_limit',
                                      'result': 'Prompt is too long'}))
        self.assertFalse(route_error(None))

    def test_compact_off_env(self):
        self.assertEqual(COMPACT_OFF_ENV['DISABLE_AUTO_COMPACT'], '1')
        self.assertGreater(int(COMPACT_OFF_ENV['CLAUDE_CODE_BLOCKING_LIMIT_OVERRIDE']), 10 ** 8)


@unittest.skipUnless(HARBOR, 'needs Harbor (the agent module imports it)')
class DoneOwnerTest(unittest.TestCase):
    def test_mode_varies_done_owner(self):
        spec = modes.ARM_MODES['done-owner']
        self.assertEqual(spec['vary'], 'done_owner')
        self.assertEqual(spec['arms'], ['none', 'first'])
        self.assertEqual(spec['base'], 'solve')

    def test_texts_name_the_file_and_the_owner(self):
        self.assertIn(DONE_FILE, OWNER_TEXT % DONE_FILE)
        self.assertIn('You own "done"', OWNER_TEXT % DONE_FILE)
        self.assertIn('You own "done"', SOLO_DONE_TEXT % DONE_FILE)
        other = OTHER_TEXT % ('r1', 'r1', DONE_FILE, 'r1', 'r1')
        self.assertIn('r1 owns "done"', other)
        self.assertNotIn('You own', other)
        # 2026-11-27 team arm: r2 polled for DONE.txt every 3 s for 105 minutes after its part was done
        self.assertIn('sleep 300', other)
        self.assertIn('do not poll for the file in a tight loop', other)

    def test_options_default_off(self):
        options = OrgAgentOptions()
        self.assertIsNone(options.done_owner)
        self.assertEqual(options.snapshot_every_sec, 0)
        self.assertEqual(options.member_compact, 'cli')
        self.assertEqual(options.error_relaunches, 5)
        self.assertEqual(options.owner_recheck_sec, 300)
        self.assertFalse(options.keep_going)
        # 2026-11-27 batch 2: every member ended its turn 5-30 minutes into a 2-hour or 8-hour attempt
        self.assertIn('42 minutes away', KEEP_GOING_TEXT % 42)
        self.assertIn('Do not take the task as complete', KEEP_GOING_TEXT % 42)

    def test_keep_going_leaves_the_owner_its_stop(self):
        """Under keep_going the owner of "done" (and the solo with the stop rule) must still be able to end the
        attempt: the workers' text says "Do not take the task as complete", which would take that away."""
        worker = keep_going_text('r2', 'r1', 42 * 60 + 5)
        self.assertEqual(worker, KEEP_GOING_TEXT % 42)
        self.assertEqual(keep_going_text('r1', None, 600), KEEP_GOING_TEXT % 10)
        for owner_text in (keep_going_text('r1', 'r1', 42 * 60 + 5), keep_going_text('r3', 'r3', 42 * 60)):
            self.assertIn('42 minutes away', owner_text)
            self.assertIn('You own "done"', owner_text)
            self.assertIn('write %s now' % DONE_FILE, owner_text)
            self.assertNotIn('Do not take the task as complete', owner_text)

    def test_owner_stays_and_is_asked_again(self):
        self.assertIn('Stay until you have written it', OWNER_TEXT % DONE_FILE)
        again = OWNER_RECHECK_TEXT % (DONE_FILE, 'r2, r3 are', DONE_FILE, DONE_FILE)
        self.assertIn('is not written yet and r2, r3 are still working', again)
        self.assertIn('starting again in a new session', RESTART_TEXT % ('blocking_limit', '03:10:00 UTC'))

    def test_done_writers_from_the_command_log(self):
        rows = [{'member': 'r2', 'command': 'pytest -q'},
                {'member': 'r1', 'command': 'cat > /orgbench/team/DONE.txt', 'tool': 'write_file'},
                {'member': 'r3', 'command': 'cat /orgbench/team/DONE.txt'},
                'not json']
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / 'commands.jsonl'
            log.write_text('\n'.join(r if isinstance(r, str) else json.dumps(r) for r in rows), encoding='utf-8')
            self.assertEqual(OrgAgent._done_writers(log), ['r1', 'r3'])
            self.assertEqual(OrgAgent._done_writers(Path(folder) / 'missing.jsonl'), [])


if __name__ == '__main__':
    unittest.main()
