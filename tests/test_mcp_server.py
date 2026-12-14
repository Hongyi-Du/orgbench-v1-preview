"""bin/orgbench_mcp.py: members' `run` and `write_file` tools, checked against a stand-in exec bridge.

write_file must carry contents with quotes, newlines and backslashes byte for byte as stdin (no shell quoting), and
run must pass the command and timeout through unchanged.
"""
import asyncio
import base64
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / 'bin' / 'orgbench_mcp.py'
CONTENT = "#include <cstdio>\nint main() {\n  char c = 'x';\n  std::printf(\"%c\\n\", c);  // \"quoted\" and 'single'\n}\n"


class McpServerTest(unittest.TestCase):
    def test_tools_reach_the_bridge_unchanged(self):
        requests = []

        async def bridge(reader, writer):
            request = json.loads(await reader.readline())
            requests.append(request)
            reply = {'stdout': 'out\n', 'stderr': '', 'return_code': 0 if 'fail' not in request['command'] else 7}
            writer.write((json.dumps(reply) + '\n').encode('utf-8'))
            await writer.drain()
            writer.close()

        async def run():
            server = await asyncio.start_server(bridge, '127.0.0.1', 0)
            port = server.sockets[0].getsockname()[1]
            env = dict(os.environ, ORGBENCH_EXEC_PORT=str(port), ORGBENCH_EXEC_TOKEN='secret')
            proc = await asyncio.create_subprocess_exec(
                sys.executable, '-I', '-S', '-B', '-X', 'utf8', str(SERVER), 'r2', env=env,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            messages = [
                {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                 'params': {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 't'}}},
                {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
                {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
                {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call',
                 'params': {'name': 'write_file', 'arguments': {'path': '/app/src/a b.cpp', 'content': CONTENT}}},
                {'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call',
                 'params': {'name': 'run', 'arguments': {'command': "make -j2 && echo 'ok'", 'timeout_seconds': 900}}},
                {'jsonrpc': '2.0', 'id': 5, 'method': 'tools/call',
                 'params': {'name': 'run', 'arguments': {'command': 'fail now'}}},
                {'jsonrpc': '2.0', 'id': 6, 'method': 'resources/list'},
            ]
            for message in messages:
                proc.stdin.write((json.dumps(message) + '\n').encode('utf-8'))
                await proc.stdin.drain()
            proc.stdin.close()
            out, err = await asyncio.wait_for(proc.communicate(), timeout=30)
            server.close()
            return [json.loads(line) for line in out.decode('utf-8').splitlines() if line.strip()], err.decode()

        replies, err = asyncio.run(run())
        by_id = {r['id']: r for r in replies}
        self.assertEqual(sorted(by_id), [1, 2, 3, 4, 5, 6], err)       # no reply to the notification
        self.assertEqual(by_id[1]['result']['protocolVersion'], '2025-06-18')
        self.assertEqual([t['name'] for t in by_id[2]['result']['tools']], ['run', 'write_file'])

        write, run_ok, run_fail = requests
        self.assertEqual((write['token'], write['member']), ('secret', 'r2'))
        self.assertEqual(base64.b64decode(write['stdin_b64']).decode('utf-8'), CONTENT)
        self.assertIn("cat > '/app/src/a b.cpp'", write['command'])
        self.assertFalse(by_id[3]['result']['isError'])

        self.assertEqual((run_ok['command'], run_ok['timeout']), ("make -j2 && echo 'ok'", 900))
        self.assertNotIn('stdin_b64', run_ok)
        self.assertIn('[exit code 0]', by_id[4]['result']['content'][0]['text'])

        self.assertTrue(by_id[5]['result']['isError'])
        self.assertIn('[exit code 7]', by_id[5]['result']['content'][0]['text'])
        self.assertEqual(by_id[6]['error']['code'], -32601)


if __name__ == '__main__':
    unittest.main()
