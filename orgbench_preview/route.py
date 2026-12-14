"""Model route of the host-side CLI processes (members and the improver; Claude Code).

`route` chooses where model calls go:
- 'user-settings': the endpoint the user's own Claude Code sessions use, from the env block of ~/.claude/settings.json.
  ANTHROPIC_BASE_URL (and CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS) go into the process environment. The token is read by
  the CLI itself through apiKeyHelper (bin/route_token.py, named in a generated settings file that holds a command,
  never the token), so the token is in no environment a member's shell inherits and in no file or log.
- 'env': the calling process's own ANTHROPIC_BASE_URL / ANTHROPIC_API_KEY / ANTHROPIC_AUTH_TOKEN /
  CLAUDE_CODE_OAUTH_TOKEN are passed through (the usual way on another machine or in CI). These ARE visible to the
  member's shell; use 'user-settings' when that matters.
- 'subscription': the CLI's own claude.ai login (~/.claude/.credentials.json, your own plan): no
  endpoint, no credential variable and no apiKeyHelper. The login lives in the CLI's default config folder, so every
  CLI process of the run uses that folder (a per-process CLAUDE_CONFIG_DIR would not see the login), and they share
  its one token-refresh lock; the login is never copied.
- 'auto': 'user-settings' when that file names an endpoint and a token, else 'env'.

The default is 'subscription' (DEFAULT). An endpoint in the user's settings may be a relay that was never meant for
benchmark runs, so a run reaches it only when it names 'user-settings' or 'auto' itself.

Every CLI process also gets `--setting-sources project`, so the user's hooks, plugins, permissions, MCP servers and
model-alias remaps are never loaded; models are always passed by full id.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
USER_SETTINGS = Path(os.path.expanduser('~/.claude/settings.json'))
CLI_LOGIN = Path(os.path.expanduser('~/.claude/.credentials.json'))
ROUTES = ('auto', 'user-settings', 'env', 'subscription')
DEFAULT = 'subscription'   # never the endpoint in the user's settings unless a run names it (module docstring)
KEEP_ENV = ('PATH', 'HOME', 'USERPROFILE', 'HOMEDRIVE', 'HOMEPATH', 'APPDATA', 'LOCALAPPDATA', 'PROGRAMDATA',
            'SYSTEMROOT', 'SystemRoot', 'WINDIR', 'COMSPEC', 'TEMP', 'TMP', 'OS', 'PATHEXT', 'NUMBER_OF_PROCESSORS',
            'PROCESSOR_ARCHITECTURE', 'LANG', 'LC_ALL', 'TERM', 'SHELL', 'USER', 'LOGNAME', 'TMPDIR')
ROUTE_KEYS = ('ANTHROPIC_BASE_URL', 'CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS')
PASS_KEYS = ('ANTHROPIC_BASE_URL', 'ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'CLAUDE_CODE_OAUTH_TOKEN',
             'CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS')
CREDENTIAL_KEYS = ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'CLAUDE_CODE_OAUTH_TOKEN')


def user_env() -> dict:
    """The env block of the user's Claude Code settings (read at call time; {} when absent or unreadable)."""
    try:
        return json.loads(USER_SETTINGS.read_text(encoding='utf-8')).get('env') or {}
    except (OSError, ValueError):
        return {}


def resolve(route: str = DEFAULT) -> str:
    if route not in ROUTES:
        raise ValueError('route must be one of %s, not %r' % (', '.join(ROUTES), route))
    if route == 'auto':
        user = user_env()
        return 'user-settings' if user.get('ANTHROPIC_BASE_URL') and user.get('ANTHROPIC_AUTH_TOKEN') else 'env'
    return route


def _host(url: str | None) -> str | None:
    return re.sub(r'^https?://', '', url or '').split('/')[0] or None


def status(route: str = DEFAULT) -> dict:
    """Whether the route is usable, without a model call and without returning any credential."""
    route = resolve(route)
    if route == 'subscription':
        try:
            login = json.loads(CLI_LOGIN.read_text(encoding='utf-8')).get('claudeAiOauth') or {}
        except (OSError, ValueError, AttributeError):
            login = {}
        present = bool(login.get('refreshToken') or login.get('accessToken'))
        return {'route': route, 'host': 'api.anthropic.com', 'login': 'claude.ai' if present else None,
                'subscription': login.get('subscriptionType'), 'rate_limit_tier': login.get('rateLimitTier'),
                'ok': present}
    if route == 'user-settings':
        user = user_env()
        host = _host(str(user.get('ANTHROPIC_BASE_URL') or ''))
        return {'route': route, 'host': host, 'token_present': bool(user.get('ANTHROPIC_AUTH_TOKEN')),
                'ok': bool(host and user.get('ANTHROPIC_AUTH_TOKEN'))}
    present = [key for key in CREDENTIAL_KEYS if os.environ.get(key)]
    return {'route': route, 'host': _host(os.environ.get('ANTHROPIC_BASE_URL')) or 'api.anthropic.com',
            'credential_vars': present, 'ok': bool(present)}


def settings_file(state_dir: str | Path) -> Path:
    """Write the apiKeyHelper settings file (it holds a command, never the token) and return its path."""
    path = Path(state_dir).resolve() / 'route-settings.json'   # absolute: the CLI runs in another folder
    path.parent.mkdir(parents=True, exist_ok=True)
    helper = '"%s" -I -S -B "%s"' % (Path(sys.executable).as_posix(), (ROOT / 'bin' / 'route_token.py').as_posix())
    path.write_text(json.dumps({'apiKeyHelper': helper}) + '\n', encoding='utf-8')
    return path


def cli_env(route: str, model: str, extra: dict | None = None) -> dict:
    """Environment of one CLI process: a short allow-list, the route's variables, the background-model pin, extras."""
    env = {key: os.environ[key] for key in KEEP_ENV if key in os.environ}
    resolved = resolve(route)
    extra = dict(extra or {})
    if resolved == 'user-settings':
        user = user_env()
        env.update({key: str(user[key]) for key in ROUTE_KEYS if user.get(key)})
    elif resolved == 'env':
        env.update({key: os.environ[key] for key in PASS_KEYS if os.environ.get(key)})
    else:   # subscription: no endpoint and no credential; the login is in the default config folder
        extra.pop('CLAUDE_CONFIG_DIR', None)
    # the CLI's own background (haiku-class) calls go to the run's model, which the route is known to serve
    env['ANTHROPIC_DEFAULT_HAIKU_MODEL'] = model
    env.update(extra)
    return env


def cli_settings_args(route: str, state_dir: str | Path) -> list[str]:
    return ['--settings', settings_file(state_dir).as_posix()] if resolve(route) == 'user-settings' else []
