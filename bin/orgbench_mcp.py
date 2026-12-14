"""MCP server (stdio) that gives one OrgBench member two tools on its trial's environment: `run` and `write_file`,
plus, when the agent lists them in ORGBENCH_TOOLS, the approval tools (`reviews`, `approve`, `reject`) and the
department tools (`usage`, `audit_log`).

Members of the OrgAgent reach the task container only through the exec bridge (orgbench_preview/exec_bridge.py).
Through the shell entry (bin/orgbench-exec) a file's contents had to travel inside a shell command, and the member
CLI's permission check refuses multi-line commands whose quoting the contents break (Glaze smokes, 2026-11-18). These
tools take the command and the file contents as plain JSON strings, so no host shell ever parses them.

Usage (the agent writes this into the member's MCP config): python -I -S -B -X utf8 orgbench_mcp.py <member>
The bridge address comes from ORGBENCH_EXEC_PORT / ORGBENCH_EXEC_TOKEN. Messages are newline-delimited JSON-RPC 2.0
on stdin/stdout; nothing else is written to stdout.
"""
import base64
import json
import os
import shlex
import socket
import sys

SERVER = {'name': 'orgbench-env', 'version': '0.1.0'}
DEFAULT_PROTOCOL = '2025-06-18'
MAX_TEXT = 200_000

TOOLS = [
    {'name': 'run',
     'description': ('Run a shell command (bash -c) inside the task environment, in its working directory, and return '
                     'its output and exit code. Builds and full test runs can take minutes: pass timeout_seconds to '
                     'cover them.'),
     'inputSchema': {'type': 'object', 'properties': {
         'command': {'type': 'string', 'description': 'The shell command.'},
         'timeout_seconds': {'type': 'integer', 'description': 'Stop the command after this many seconds '
                             '(default 600, at most 1800).'}},
         'required': ['command']}},
    {'name': 'write_file',
     'description': ('Create or replace a file inside the task environment with exactly the given content. Parent '
                     'folders are created. A relative path is relative to the working directory.'),
     'inputSchema': {'type': 'object', 'properties': {
         'path': {'type': 'string', 'description': 'File path inside the task environment.'},
         'content': {'type': 'string', 'description': 'The complete new content of the file.'}},
         'required': ['path', 'content']}},
]


# The approval tools are offered only when the trial's rule book has approval rules (the agent sets
# ORGBENCH_REVIEW_TOOLS=1); a trial without rules keeps exactly the two tools above.
REVIEW_TOOLS = [
    {'name': 'reviews',
     'description': ('List the approval requests that wait for your decision (other members\' held commands) and the '
                     'state of your own requests.'),
     'inputSchema': {'type': 'object', 'properties': {}}},
    {'name': 'approve',
     'description': ('Approve another member\'s held command (by request id, e.g. q3). They then send the same '
                     'command again and it runs.'),
     'inputSchema': {'type': 'object', 'properties': {
         'request': {'type': 'string', 'description': 'The request id.'},
         'note': {'type': 'string', 'description': 'Optional note for the requester.'}},
         'required': ['request']}},
    {'name': 'reject',
     'description': 'Reject another member\'s held command (by request id), with a reason.',
     'inputSchema': {'type': 'object', 'properties': {
         'request': {'type': 'string', 'description': 'The request id.'},
         'reason': {'type': 'string', 'description': 'Why.'}},
         'required': ['request', 'reason']}},
]


# Department tools (the agent lists the extra tools a member gets in ORGBENCH_TOOLS, e.g. "usage,audit_log").
DEPARTMENT_TOOLS = [
    {'name': 'usage',
     'description': ('Show what the organization has used so far in this task (memory, CPU time, disk, tokens) '
                     'against its budget.'),
     'inputSchema': {'type': 'object', 'properties': {}}},
    {'name': 'audit_log',
     'description': ('Audit department: the commands members have run in the environment so far, with the end of each '
                     'output and any rule decision, newest last. Filter by member or by text; entry=N shows one '
                     'command with its output in full.'),
     'inputSchema': {'type': 'object', 'properties': {
         'member': {'type': 'string', 'description': 'Only this member\'s commands.'},
         'contains': {'type': 'string', 'description': 'Only commands whose text or output contains this.'},
         'last': {'type': 'integer', 'description': 'How many of the matching commands to show (default 20, at '
                  'most 100).'},
         'entry': {'type': 'integer', 'description': 'Show this one entry in full instead.'}}}},
]


def offered_tools() -> list:
    names = {n.strip() for n in os.environ.get('ORGBENCH_TOOLS', '').split(',') if n.strip()}
    if os.environ.get('ORGBENCH_REVIEW_TOOLS') == '1':
        names |= {'reviews', 'approve', 'reject'}
    return TOOLS + [t for t in REVIEW_TOOLS + DEPARTMENT_TOOLS if t['name'] in names]


def bridge_call(member: str, command: str, timeout, stdin: bytes | None = None, **extra) -> dict:
    port, token = os.environ.get('ORGBENCH_EXEC_PORT'), os.environ.get('ORGBENCH_EXEC_TOKEN')
    if not port or not token:
        return {'stdout': '', 'stderr': 'not inside an OrgBench trial (no bridge address)\n', 'return_code': 3}
    request = {'token': token, 'member': member, 'command': command, 'timeout': timeout}
    request.update({key: value for key, value in extra.items() if value is not None})
    if stdin is not None:
        request['stdin_b64'] = base64.b64encode(stdin).decode('ascii')
    try:
        # the connection stays fully open until the reply: Windows drops half-closed sockets after 120 s
        with socket.create_connection(('127.0.0.1', int(port))) as conn:
            conn.sendall((json.dumps(request) + '\n').encode('utf-8'))
            chunks = []
            while True:
                chunk = conn.recv(1 << 16)
                if not chunk:
                    break
                chunks.append(chunk)
        return json.loads(b''.join(chunks).decode('utf-8'))
    except (OSError, ValueError) as error:
        return {'stdout': '', 'stderr': 'the trial bridge is unreachable (%s); the trial may have ended\n' % error,
                'return_code': 4}


def render(reply: dict) -> str:
    text = (reply.get('stdout') or '') + (reply.get('stderr') or '')
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT] + '\n[output cut at %d characters]\n' % MAX_TEXT
    return text + ('' if text.endswith('\n') or not text else '\n') + '[exit code %s]' % reply.get('return_code')


def call_tool(member: str, name: str, arguments: dict) -> dict:
    if name == 'run':
        command = arguments.get('command')
        if not isinstance(command, str) or not command.strip():
            return {'content': [{'type': 'text', 'text': 'run needs a non-empty "command" string'}], 'isError': True}
        reply = bridge_call(member, command, arguments.get('timeout_seconds'), tool='run')
    elif name == 'write_file':
        path, content = arguments.get('path'), arguments.get('content')
        if not isinstance(path, str) or not path or not isinstance(content, str):
            return {'content': [{'type': 'text', 'text': 'write_file needs "path" and "content" strings'}],
                    'isError': True}
        quoted = shlex.quote(path)
        command = 'mkdir -p -- "$(dirname -- %s)" && cat > %s && echo "wrote %d bytes to %s"' % (
            quoted, quoted, len(content.encode('utf-8')), path.replace('"', ''))
        reply = bridge_call(member, command, 120, stdin=content.encode('utf-8'), tool='write_file', path=path)
    elif name in ('reviews', 'approve', 'reject') and any(t['name'] == name for t in offered_tools()):
        request_id = arguments.get('request')
        if name != 'reviews' and (not isinstance(request_id, str) or not request_id.strip()):
            return {'content': [{'type': 'text', 'text': '%s needs a "request" id' % name}], 'isError': True}
        reply = bridge_call(member, '', None, op=name, request=request_id,
                            note=arguments.get('note'), reason=arguments.get('reason'))
    elif name in ('usage', 'audit_log') and any(t['name'] == name for t in offered_tools()):
        extra = {}
        if name == 'audit_log':   # the request's own "member" is the caller; the filter travels as filter_member
            extra = {'filter_member': arguments.get('member'), 'contains': arguments.get('contains'),
                     'last': arguments.get('last'), 'entry': arguments.get('entry')}
        reply = bridge_call(member, '', None, op=name, **extra)
    else:
        return {'content': [{'type': 'text', 'text': 'unknown tool %r' % name}], 'isError': True}
    return {'content': [{'type': 'text', 'text': render(reply)}], 'isError': reply.get('return_code') != 0}


def handle(member: str, message: dict):
    method, mid = message.get('method'), message.get('id')
    params = message.get('params') or {}
    if mid is None:      # a notification (notifications/initialized, notifications/cancelled, ...)
        return None
    if method == 'initialize':
        result = {'protocolVersion': params.get('protocolVersion') or DEFAULT_PROTOCOL,
                  'capabilities': {'tools': {'listChanged': False}}, 'serverInfo': SERVER}
    elif method == 'ping':
        result = {}
    elif method == 'tools/list':
        result = {'tools': offered_tools()}
    elif method == 'tools/call':
        result = call_tool(member, params.get('name'), params.get('arguments') or {})
    else:
        return {'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32601, 'message': 'method not found: %s' % method}}
    return {'jsonrpc': '2.0', 'id': mid, 'result': result}


def main(argv) -> int:
    if len(argv) != 1:
        sys.stderr.write('usage: orgbench_mcp.py <member>\n')
        return 2
    member = argv[0]
    stdin = sys.stdin.buffer
    out = sys.stdout.buffer
    for raw in stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            message = json.loads(line.decode('utf-8'))
        except ValueError:
            reply = {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'parse error'}}
        else:
            reply = handle(member, message) if isinstance(message, dict) else None
        if reply is not None:
            out.write((json.dumps(reply) + '\n').encode('utf-8'))
            out.flush()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
