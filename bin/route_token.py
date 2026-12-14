"""apiKeyHelper of the OrgBench preview's CLI processes (named in the generated route-settings.json).

Prints the token of the endpoint the user's own Claude Code sessions use, from the env block of ~/.claude/settings.json.
Only the CLI runs this, at start-up and when it refreshes; the token is in no process environment that members' or
the improver's shells inherit, and the runner never writes it to a file or log. Members cannot run it: their shell
allows only their task entry, sleep and date, and reads outside their own folder are refused.
"""
import json
import os
import sys

with open(os.path.expanduser('~/.claude/settings.json'), encoding='utf-8') as handle:
    sys.stdout.write(str((json.load(handle).get('env') or {}).get('ANTHROPIC_AUTH_TOKEN') or ''))
