"""The member entry client must keep its connection fully open while it waits for the reply.

On Windows a socket whose sending side was shut down (half-closed) is dropped after 120 s (WinError 10060), so every
command longer than two minutes came back as "the trial bridge is unreachable" while it went on running in the
environment (Glaze smokes, 2026-11-18). This test fails if the client half-closes: the stand-in bridge reports
whether it saw end-of-file from the client before it replied.
"""
import asyncio
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLIENT = ROOT / 'bin' / 'orgbench_exec_client.py'


class ClientKeepsConnectionOpenTest(unittest.TestCase):
    def test_no_half_close_before_reply(self):
        seen = {}

        async def handle(reader, writer):
            seen['request'] = json.loads(await reader.readline())
            try:
                extra = await asyncio.wait_for(reader.read(1), timeout=1.0)
                seen['eof_before_reply'] = extra == b''
            except asyncio.TimeoutError:
                seen['eof_before_reply'] = False
            writer.write((json.dumps({'stdout': 'ok\n', 'stderr': '', 'return_code': 0}) + '\n').encode('utf-8'))
            await writer.drain()
            writer.close()

        async def run():
            server = await asyncio.start_server(handle, '127.0.0.1', 0)
            port = server.sockets[0].getsockname()[1]
            env = dict(os.environ, ORGBENCH_EXEC_PORT=str(port), ORGBENCH_EXEC_TOKEN='t')
            proc = await asyncio.create_subprocess_exec(
                sys.executable, '-I', '-S', '-B', '-X', 'utf8', str(CLIENT), 'r1', 'true', env=env,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            out, err = await asyncio.wait_for(proc.communicate(), timeout=30)
            server.close()
            # Windows text-mode stdout writes CRLF; the line ending is not what this test is about
            return proc.returncode, out.decode().replace('\r\n', '\n'), err.decode()

        code, out, err = asyncio.run(run())
        self.assertEqual((code, out, err), (0, 'ok\n', ''))
        self.assertEqual(seen['request']['command'], 'true')
        self.assertFalse(seen['eof_before_reply'], 'the client half-closed its connection before the reply')


if __name__ == '__main__':
    unittest.main()
