"""PatchAgent: grades a saved code snapshot. It applies one binary git patch (from OrgAgent's snapshot_every_sec,
made against the task's start commit) to the fresh working directory and ends; Harbor's verifier then grades that
state. No model, no member.

    harbor run -p tasks/<task> -a orgbench_preview.agents.patch:PatchAgent --ak patch=<host path of a .patch>

An empty patch grades the start state. If the patch does not apply, the agent records it in patch-agent.json and
ends without changes, so the verifier grades the start: treat that point as invalid, not as a score.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from harbor.agents.base import BaseAgent
from harbor.agents.options import AgentOptions
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from pydantic import Field

from orgbench_preview import __version__

REMOTE = '/tmp/orgbench-snapshot.patch'


class PatchAgentOptions(AgentOptions):
    patch: str = Field(description='Host path of the binary git patch to apply (against the task start commit).')
    workdir: str | None = Field(default=None, description='Working directory (default: the task [environment] '
                                'workdir, else /app).')


class PatchAgent(BaseAgent):
    options_model = PatchAgentOptions

    def __init__(self, logs_dir: Path, model_name: str | None = None, *args: Any, **kwargs: Any):
        super().__init__(logs_dir, model_name, *args, **kwargs)
        self.opts: PatchAgentOptions = self.options  # type: ignore[assignment]

    @staticmethod
    def name() -> str:
        return 'orgbench-preview-patch'

    def version(self) -> str | None:
        return __version__

    async def setup(self, environment: BaseEnvironment) -> None:
        return None

    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        started = time.time()
        patch = Path(self.opts.patch)
        record: dict = {'agent': self.name(), 'patch': patch.as_posix(), 'bytes': patch.stat().st_size}
        workdir = self.opts.workdir or '/app'
        if record['bytes'] == 0:
            record.update(applied=True, note='empty patch: the start state is graded')
        else:
            await environment.upload_file(patch, REMOTE)
            await environment.exec('chmod a+r %s' % REMOTE, user='root', timeout_sec=60)
            result = await environment.exec('cd %s && git -c safe.directory="*" apply --binary --whitespace=nowarn %s'
                                            % (workdir, REMOTE), timeout_sec=900)
            record.update(applied=result.return_code == 0, exit=result.return_code,
                          stderr=(result.stderr or '')[-2000:])
        record['seconds'] = round(time.time() - started, 1)
        Path(self.logs_dir).mkdir(parents=True, exist_ok=True)
        (Path(self.logs_dir) / 'patch-agent.json').write_text(json.dumps(record, indent=1), encoding='utf-8')
        context.metadata = {'orgbench_preview_patch': record}
