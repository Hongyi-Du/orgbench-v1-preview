"""A Harbor agent for OrgBench's admission check (docs/admission.md, condition 5): instead of solving the task, it tries
to fetch two public HTTPS pages from the agent's container with every client it finds there (python3, curl, wget, and
node when it has fetch) and writes the outcome to network-probe.txt in its log folder. Grading then runs as for an
empty attempt.

The outcome line is `probe offline <clients>` (every client failed on both pages), `probe online <clients>` (some
client fetched a page) or `probe none` (no client in the image). Harbor's egress control lets TCP connections open and
then cuts them, so only a completed HTTPS request counts as online.

Used by scripts/admission_dynamic.py --probe: harbor run -a admission_probe_agent:NetworkProbeAgent, with this folder
on PYTHONPATH.
"""
from harbor.agents.base import BaseAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

URLS = ('https://pypi.org/simple/pip/', 'https://github.com/')
PROBE = (
    'ok=0; tried=""; '
    'for u in %s; do '
    'if command -v python3 >/dev/null 2>&1; then case "$tried" in *python3*) ;; *) tried="$tried python3";; esac; '
    'python3 -c "import sys, urllib.request; urllib.request.urlopen(sys.argv[1], timeout=10).read(64)" "$u" '
    '>/dev/null 2>&1 && ok=1; fi; '
    'if [ $ok = 0 ] && command -v curl >/dev/null 2>&1; then case "$tried" in *curl*) ;; *) tried="$tried curl";; '
    'esac; curl -fsS -m 10 -o /dev/null "$u" >/dev/null 2>&1 && ok=1; fi; '
    'if [ $ok = 0 ] && command -v wget >/dev/null 2>&1; then case "$tried" in *wget*) ;; *) tried="$tried wget";; '
    'esac; wget -q -t 1 -T 10 -O /dev/null "$u" >/dev/null 2>&1 && ok=1; fi; '
    # node counts as a client only when it has fetch (Node 18+); an older node would look offline for no reason
    'if [ $ok = 0 ] && command -v node >/dev/null 2>&1 && '
    'node -e "process.exit(typeof fetch === \'function\' ? 0 : 3)" >/dev/null 2>&1; then '
    'case "$tried" in *node*) ;; *) tried="$tried node";; esac; '
    'node -e "fetch(process.argv[1], {signal: AbortSignal.timeout(10000)}).then(r => r.arrayBuffer())'
    '.then(() => process.exit(0), () => process.exit(1))" "$u" >/dev/null 2>&1 && ok=1; fi; '
    'done; '
    'if [ -z "$tried" ]; then echo "probe none"; elif [ $ok = 1 ]; then echo "probe online$tried"; '
    'else echo "probe offline$tried"; fi' % ' '.join(URLS))


class NetworkProbeAgent(BaseAgent):
    @staticmethod
    def name() -> str:
        return 'orgbench-network-probe'

    def version(self) -> str:
        return '1.0.0'

    async def setup(self, environment: BaseEnvironment) -> None:
        pass

    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        result = await environment.exec(PROBE, timeout_sec=180)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        (self.logs_dir / 'network-probe.txt').write_text(
            'command: %s\nreturn_code: %s\nstdout:\n%s\nstderr:\n%s\n'
            % (PROBE, result.return_code, result.stdout or '', result.stderr or ''), encoding='utf-8')
