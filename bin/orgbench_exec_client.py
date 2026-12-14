"""Client of the OrgBench exec bridge (see orgbench_preview/exec_bridge.py): send one command, print its output.

Usage: orgbench-exec <member> '<command>' [--stdin] [--timeout SECONDS]
The bridge's port and secret come from ORGBENCH_EXEC_PORT / ORGBENCH_EXEC_TOKEN, set by the agent for its members.
Exit code: the command's; 2 usage error; 3 not inside a trial; 4 bridge unreachable.
"""
import base64
import json
import os
import socket
import sys


def main(argv):
    args = list(argv)
    use_stdin = '--stdin' in args
    if use_stdin:
        args.remove('--stdin')
    timeout = None
    if '--timeout' in args:
        index = args.index('--timeout')
        try:
            timeout = int(args[index + 1])
        except (IndexError, ValueError):
            sys.stderr.write('orgbench-exec: --timeout needs a number of seconds\n')
            return 2
        del args[index:index + 2]
    if len(args) != 2:
        sys.stderr.write("usage: orgbench-exec <member> '<command>' [--stdin] [--timeout SECONDS]\n")
        return 2
    member, command = args
    port, token = os.environ.get('ORGBENCH_EXEC_PORT'), os.environ.get('ORGBENCH_EXEC_TOKEN')
    if not port or not token:
        sys.stderr.write('orgbench-exec: not inside an OrgBench trial (no bridge address)\n')
        return 3
    request = {'token': token, 'member': member, 'command': command, 'timeout': timeout}
    if use_stdin:
        request['stdin_b64'] = base64.b64encode(sys.stdin.buffer.read()).decode('ascii')
    try:
        with socket.create_connection(('127.0.0.1', int(port))) as conn:
            # One request line; the bridge reads up to the newline. The connection stays fully open while the command
            # runs: on Windows a half-closed socket (shutdown SHUT_WR) is dropped after 120 s with WinError 10060, which
            # cut every command longer than two minutes off from its reply (tests/test_exec_client.py).
            conn.sendall((json.dumps(request) + '\n').encode('utf-8'))
            chunks = []
            while True:
                chunk = conn.recv(1 << 16)
                if not chunk:
                    break
                chunks.append(chunk)
    except OSError as error:
        sys.stderr.write('orgbench-exec: the trial bridge is unreachable (%s); the trial may have ended\n' % error)
        return 4
    try:
        reply = json.loads(b''.join(chunks).decode('utf-8'))
    except ValueError:
        sys.stderr.write('orgbench-exec: no reply from the bridge; the trial may have ended\n')
        return 4
    sys.stdout.write(reply.get('stdout') or '')
    sys.stdout.flush()
    sys.stderr.write(reply.get('stderr') or '')
    return int(reply.get('return_code', 1))


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
