"""Offline check of all five modes on the toy tasks (stand-in members and improver; Harbor and Docker run for real).

Usage: python -X utf8 scripts/dry_all_modes.py [RUNS_ROOT]   (the Python that has Harbor 0.24; ORGBENCH_PYTHON overrides)
For each mode it runs `python -m orgbench_preview run --mode M --dry` and then checks the run folder: attempts and
improvements recorded, rewards present, and the state switches visible in the files (notes carried or not, sessions
resumed or not, harness reset per task or not). Prints one JSON line per mode and a final verdict.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = os.environ.get('ORGBENCH_PYTHON') or sys.executable
TASKS = [(ROOT / 'tasks' / 'toy-stats').as_posix(), (ROOT / 'tasks' / 'toy-text').as_posix()]
MODES = {
    'solve': ['--attempts', '1'],
    'improve': ['--generations', '2', '--holdout', (ROOT / 'tasks' / 'toy-text').as_posix()],
    'joint-keep': [],
    'joint-clear': [],
    'joint-reset': ['--generations', '2'],
}


def lines(path):
    return [json.loads(x) for x in path.read_text(encoding='utf-8').split('\n') if x.strip()] if path.exists() else []


def check(mode, run_dir):
    attempts, improvements = lines(run_dir / 'attempts.jsonl'), lines(run_dir / 'improve.jsonl')
    problems = []
    if not attempts:
        problems.append('no attempts')
    if any(a.get('exception') for a in attempts):
        problems.append('exceptions: %s' % [a.get('exception') for a in attempts if a.get('exception')][:2])
    if any(a.get('reward') is None for a in attempts):
        problems.append('missing rewards')
    stats = [a for a in attempts if a['task'] == 'toy-stats']
    if stats and any(a.get('reward') != 1.0 for a in stats):
        problems.append('toy-stats should score 1.0 with the stand-in member')
    expected_improvements = {'solve': 0, 'improve': 1, 'joint-keep': 1, 'joint-clear': 1, 'joint-reset': 2}[mode]
    if len(improvements) != expected_improvements:
        problems.append('improvements %d, expected %d' % (len(improvements), expected_improvements))
    notes = sorted((run_dir / 'memory').glob('*/out/notes.txt'))
    if mode == 'joint-keep':
        last = notes[-1].read_text(encoding='utf-8').count('note from') if notes else 0
        if last < 2:
            problems.append('joint-keep: notes were not carried (last notes have %d lines)' % last)
        sessions = lines(run_dir / 'attempts.jsonl')
        if not (run_dir / 'state' / 'members' / 'sessions.json').exists():
            problems.append('joint-keep: no carried sessions.json')
    if mode in ('joint-clear', 'joint-reset', 'solve', 'improve') and notes:
        problems.append('%s: notes were downloaded although notes = clear' % mode)
    if mode == 'joint-reset':
        commits = [a['harness_commit'] for a in attempts]
        if len(commits) >= 3 and commits[0] != commits[2]:
            problems.append('joint-reset: the second task did not start from H0')
    if mode in ('joint-keep', 'joint-clear') and len(attempts) >= 2 and attempts[0]['harness_commit'] == \
            attempts[1]['harness_commit']:
        problems.append('%s: the harness did not change between tasks' % mode)
    if not (run_dir / 'report.zh-CN.md').exists():
        problems.append('no report')
    return {'mode': mode, 'run_dir': run_dir.as_posix(), 'attempts': len(attempts),
            'rewards': [(a['task'], a.get('reward'), a['harness_commit'][:7]) for a in attempts],
            'improvements': len(improvements), 'problems': problems}


def main(argv):
    root = Path(argv[0]) if argv else ROOT / 'runs' / ('dry-%s' % time.strftime('%Y%m%dT%H%M%SZ', time.gmtime()))
    print('runs root: %s' % root.as_posix(), flush=True)
    env = dict(os.environ, PYTHONUTF8='1', PYTHONPATH=ROOT.as_posix())
    results = []
    for mode, extra in MODES.items():
        run_dir = root / mode
        cmd = [PY, '-m', 'orgbench_preview', 'run', '--mode', mode, '--tasks'] + TASKS + extra + [
            '--dry', '--run-dir', run_dir.as_posix(), '--members', '2', '--time-limit', '120']
        done = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, encoding='utf-8')
        result = check(mode, run_dir) if run_dir.exists() else {'mode': mode, 'problems': ['no run folder']}
        result['exit'] = done.returncode
        if done.returncode:
            result['problems'].append('exit %s: %s' % (done.returncode, done.stderr[-800:]))
        results.append(result)
        print(json.dumps(result, ensure_ascii=False), flush=True)
    ok = all(not r['problems'] for r in results)
    print('ALL MODES OK' if ok else 'SOME MODES FAILED', flush=True)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
