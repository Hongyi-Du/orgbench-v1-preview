"""The 'subscription' route: member and improver CLI processes use the CLI's own claude.ai login instead of the
user-settings endpoint. Offline: no model call; the login file is a temporary stand-in."""
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orgbench_preview import route
from orgbench_preview.members import route_refused

RELAY = {'ANTHROPIC_BASE_URL': 'https://relay.invalid', 'ANTHROPIC_AUTH_TOKEN': 'relay-secret',
         'ANTHROPIC_API_KEY': 'key-secret', 'CLAUDE_CODE_OAUTH_TOKEN': 'oauth-secret'}


class SubscriptionRouteTest(unittest.TestCase):
    def test_no_endpoint_no_credential_and_the_default_config_folder(self):
        with mock.patch.dict(os.environ, RELAY):
            env = route.cli_env('subscription', 'claude-opus-5-5',
                                {'CLAUDE_CONFIG_DIR': 'X:/member/home/.claude-config', 'ORGBENCH_X': '1'})
        for key in RELAY:
            self.assertNotIn(key, env)
        # the login lives in the CLI's default config folder; a per-process folder would not have it
        self.assertNotIn('CLAUDE_CONFIG_DIR', env)
        self.assertEqual(env['ORGBENCH_X'], '1')
        self.assertEqual(env['ANTHROPIC_DEFAULT_HAIKU_MODEL'], 'claude-opus-5-5')
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(route.cli_settings_args('subscription', folder), [])   # no apiKeyHelper
            self.assertFalse((Path(folder) / 'route-settings.json').exists())

    def test_the_other_routes_keep_their_config_folder(self):
        with mock.patch.dict(os.environ, RELAY):
            env = route.cli_env('env', 'm', {'CLAUDE_CONFIG_DIR': 'X:/member/home/.claude-config'})
        self.assertEqual(env['CLAUDE_CONFIG_DIR'], 'X:/member/home/.claude-config')
        self.assertEqual(env['ANTHROPIC_AUTH_TOKEN'], 'relay-secret')

    def test_status_says_whether_there_is_a_login_and_never_returns_it(self):
        with tempfile.TemporaryDirectory() as folder:
            login = Path(folder) / '.credentials.json'
            with mock.patch.object(route, 'CLI_LOGIN', login):
                self.assertFalse(route.status('subscription')['ok'])                # no login file
                login.write_text(json.dumps({'claudeAiOauth': {
                    'accessToken': 'access-secret', 'refreshToken': 'refresh-secret', 'expiresAt': 0,
                    'subscriptionType': 'max', 'rateLimitTier': 'default_claude_max_20x'}}), encoding='utf-8')
                status = route.status('subscription')
        self.assertTrue(status['ok'])
        self.assertEqual((status['route'], status['subscription']), ('subscription', 'max'))
        self.assertNotIn('secret', json.dumps(status))

    def test_a_plan_limit_stops_the_run_like_a_refusal(self):
        """A plan's usage limit is not a server outage: relaunching cannot help until it resets, and a run cut by it is
        void, so it stops every member and the run as a 401/403 does."""
        limit = {'is_error': True, 'terminal_reason': 'api_error', 'subtype': 'success',
                 'result': 'API Error: 429 {"type":"error","error":{"type":"rate_limit_error"}}'}
        self.assertTrue(route_refused(limit))
        self.assertTrue(route_refused(dict(limit, terminal_reason='other',
                                           result="You've hit your limit \u00b7 resets 5pm (America/Chicago)")))
        self.assertTrue(route_refused(dict(limit, result='Claude AI usage limit reached|1764280800')))
        self.assertFalse(route_refused(dict(limit, is_error=False)))      # a member's own text about rate limits
        self.assertFalse(route_refused(dict(limit, result='API Error: 4290 not a status')))


HARBOR = importlib.util.find_spec('harbor') is not None


@unittest.skipUnless(HARBOR, 'needs Harbor (the agent module imports it)')
class AgentOptionTest(unittest.TestCase):
    def test_the_agent_accepts_every_route_the_runner_offers(self):
        """2026-11-28 01:19Z: batch 5 (--route subscription) ended after 56 s with no trial in either arm and no model
        call: Harbor checked the agent's route kwarg against '^(auto|user-settings|env)$', a list the subscription route
        had not been added to ("Invalid kwargs for agent 'orgbench-preview-org'")."""
        from orgbench_preview.agents.org import OrgAgentOptions
        for name in route.ROUTES:
            self.assertEqual(OrgAgentOptions(route=name).route, name)
        with self.assertRaises(ValueError):          # pydantic's ValidationError is a ValueError
            OrgAgentOptions(route='relay')


if __name__ == '__main__':
    unittest.main()
