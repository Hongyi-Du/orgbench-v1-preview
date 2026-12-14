"""Runs one Harbor 0.24 trial (CLI) and reads its result; disk and container checks before a run."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ORG_AGENT = 'orgbench_preview.agents.org:OrgAgent'


def harbor_path() -> str:
    """ORGBENCH_HARBOR, else the harbor installed next to the running Python (same venv), else PATH."""
    exe_dir = Path(sys.executable).parent
    for candidate in (os.environ.get('ORGBENCH_HARBOR'), exe_dir / 'harbor.exe', exe_dir / 'harbor',
                      exe_dir / 'Scripts' / 'harbor.exe', shutil.which('harbor')):
        if candidate and os.path.exists(candidate):
            return str(candidate)
    raise FileNotFoundError('Harbor 0.24 not found: install it (pip install harbor==0.24.0) or set ORGBENCH_HARBOR')


def task_info(task_dir: str | Path) -> dict:
    task_dir = Path(task_dir)
    with open(task_dir / 'task.toml', 'rb') as handle:
        config = tomllib.load(handle)
    instruction = (task_dir / 'instruction.md').read_text(encoding='utf-8') if (
        task_dir / 'instruction.md').exists() else ''
    return {'dir': task_dir.as_posix(), 'id': task_dir.name, 'name': (config.get('task') or {}).get('name'),
            'agent_timeout_sec': float((config.get('agent') or {}).get('timeout_sec') or 1800),
            'verifier_timeout_sec': float((config.get('verifier') or {}).get('timeout_sec') or 600),
            'workdir': (config.get('environment') or {}).get('workdir') or '/app',
            'network_mode': (config.get('environment') or {}).get('network_mode'),
            'cpus': (config.get('environment') or {}).get('cpus'),
            'memory_mb': (config.get('environment') or {}).get('memory_mb'),
            'metadata': config.get('metadata') or {}, 'instruction': instruction}


def disk_problems(floors: dict[str, float]) -> list[str]:
    problems = []
    for path, floor in floors.items():
        try:
            free = shutil.disk_usage(path).free / 1024 ** 3
        except OSError as error:
            problems.append('%s: %s' % (path, error))
            continue
        if free < floor:
            problems.append('%s has %.1f GiB free, below the floor %.1f GiB' % (path, free, floor))
    return problems


def running_containers() -> list[str]:
    try:
        done = subprocess.run(['docker', 'ps', '--format', '{{.Names}}'], capture_output=True, text=True, timeout=60)
        return [line for line in done.stdout.split('\n') if line.strip()]
    except Exception:
        return []


def run_trial(task_dir: str | Path, jobs_dir: str | Path, job_name: str, agent: str, model: str | None,
              kwargs: dict | None = None, agent_timeout_multiplier: float | None = None,
              log_path: str | Path | None = None, extra_args: list[str] | None = None) -> dict:
    """One `harbor run` of one task with one agent; returns parse_job() of its job folder."""
    jobs_dir = Path(jobs_dir)
    jobs_dir.mkdir(parents=True, exist_ok=True)
    cmd = [harbor_path(), 'run', '-p', Path(task_dir).as_posix(), '-a', agent, '-o', jobs_dir.as_posix(),
           '--job-name', job_name, '-n', '1', '-y', '-q']
    if model:
        cmd += ['-m', model]
    for key, value in (kwargs or {}).items():
        if value is None:
            continue
        if isinstance(value, bool):
            value = 'true' if value else 'false'
        cmd += ['--ak', '%s=%s' % (key, value)]
    if agent_timeout_multiplier:
        cmd += ['--agent-timeout-multiplier', '%.4f' % agent_timeout_multiplier]
    cmd += extra_args or []
    env = dict(os.environ)
    env['PYTHONUTF8'] = '1'
    env['PYTHONPATH'] = os.pathsep.join([ROOT.as_posix()] + ([env['PYTHONPATH']] if env.get('PYTHONPATH') else []))
    started = time.time()
    log = Path(log_path) if log_path else jobs_dir / ('%s.harbor.log' % job_name)
    with log.open('w', encoding='utf-8') as out:
        out.write('command: %s\n' % ' '.join(cmd))
        out.flush()
        done = subprocess.run(cmd, env=env, stdout=out, stderr=subprocess.STDOUT)
    result = parse_job(jobs_dir / job_name)
    result.update({'harbor_exit': done.returncode, 'harbor_log': log.as_posix(),
                   'wall_seconds': round(time.time() - started, 1)})
    return result


def parse_job(job_dir: str | Path) -> dict:
    job_dir = Path(job_dir)
    trials = sorted(p for p in job_dir.iterdir() if p.is_dir() and (p / 'result.json').exists()) if \
        job_dir.is_dir() else []
    if not trials:
        return {'job_dir': job_dir.as_posix(), 'trial_dir': None, 'reward': None, 'rewards': {}, 'phases': {},
                'exception': 'no trial result (see the Harbor log)'}
    trial = trials[0]
    data = json.loads((trial / 'result.json').read_text(encoding='utf-8'))
    rewards = ((data.get('verifier_result') or {}).get('rewards')) or {}
    agent_result = data.get('agent_result') or {}
    exception = data.get('exception_info')
    if isinstance(exception, dict):
        exception = '%s: %s' % (exception.get('exception_type'), str(exception.get('exception_message'))[:500])
    return {'job_dir': job_dir.as_posix(), 'trial_dir': trial.as_posix(), 'task_name': data.get('task_name'),
            'reward': rewards.get('reward'), 'rewards': rewards,
            'phases': {k: v for k, v in rewards.items() if k.startswith('p:')},
            'agent_result': {k: agent_result.get(k) for k in ('n_input_tokens', 'n_cache_tokens', 'n_output_tokens',
                                                              'cost_usd')},
            'agent_metadata': agent_result.get('metadata'), 'exception': exception,
            'started_at': data.get('started_at'), 'finished_at': data.get('finished_at')}
