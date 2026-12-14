"""The default model route is the CLI's own login, never an endpoint that the user's Claude Code settings happen to
name. No model call: only defaults and the parser are read."""
import argparse
import unittest
from unittest import mock

from orgbench_preview import __main__ as main_mod
from orgbench_preview import route


class _Stop(Exception):
    pass


class RouteDefaultTest(unittest.TestCase):
    def test_the_module_default_is_the_subscription(self):
        self.assertEqual(route.DEFAULT, 'subscription')
        self.assertEqual(route.resolve(), 'subscription')

    def test_runner_and_agent_default_to_the_subscription(self):
        from orgbench_preview.agents.org import OrgAgentOptions
        from orgbench_preview.runner import RunConfig
        self.assertEqual(RunConfig(mode='solve', tasks=[], model='m', run_dir='x').route, 'subscription')
        self.assertEqual(OrgAgentOptions().route, 'subscription')

    def test_the_command_line_defaults_to_the_subscription(self):
        captured = {}

        def grab(parser, args=None, namespace=None):
            captured['parser'] = parser
            raise _Stop

        with mock.patch.object(argparse.ArgumentParser, 'parse_args', grab):
            with self.assertRaises(_Stop):
                main_mod.main(['route'])
        sub = next(a for a in captured['parser']._actions if isinstance(a, argparse._SubParsersAction))
        self.assertEqual(sub.choices['run'].get_default('route'), 'subscription')
        self.assertEqual(sub.choices['route'].get_default('route'), 'subscription')


if __name__ == '__main__':
    unittest.main()
