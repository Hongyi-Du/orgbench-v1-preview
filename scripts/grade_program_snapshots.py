"""Grade the snapshots of a ProgramBench attempt: how the score grew while the members worked (evaluator side only).

With --snapshot-every the agent keeps the working directory's change against its start every N seconds as a binary
patch (agent/snapshots.tgz). For each patch this script starts the task's own image without network, applies the patch to
the untouched workspace, packs it the way the collect hook does and runs the task's grader. The hand-in's own score comes
from the attempt; with --hand-in the archive that was handed in is graded again as well, for attempts whose graders ran
beside several others (five graders at once overload the machine on tests that need the processor).

Usage: python -I -S -B -X utf8 scripts/grade_program_snapshots.py TASK_DIR OUT_DIR RUN_DIR [RUN_DIR ...] [--workers 2]
       [--floor-gib 160] [--every 1] [--hand-in]
A RUN_DIR is the --run-dir of one preview run with one attempt. Writes OUT_DIR/<run name>/<label>/{reward,report,
results}.json and OUT_DIR/<run name>/curve.json; graded snapshots are skipped, and so are those equal to the one before.
"""
import argparse
import concurrent.futures
import json
import secrets
import sys
import tarfile
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import admission_dynamic as admission  # noqa: E402  (docker, the disk floor)


def apply_script(patch, workspace):
    """Put a snapshot into an untouched work folder. The reference executable lies there and Git does not track it; a
    member who commits or does not ignore its own ./executable has it in the snapshot, and `git apply` refuses the
    whole patch because the file exists (treemd, 2026-12-12). The grader builds it from compile.sh anyway."""
    return ("cd '%s' && rm -f executable && { [ ! -s '%s' ] || git -c safe.directory='*' apply --binary "
            "--whitespace=nowarn '%s'; }" % (workspace, patch, patch))


PREPARE = ("mkdir -p /logs/artifacts && " + apply_script('/snapshot.patch', '/workspace') + " && tar -czf "
           "/logs/artifacts/submission.tar.gz --exclude=./executable -C /workspace . && python3 /tests/grade.py")


AGAIN = 'mkdir -p /logs/artifacts && cp /hand-in.tar.gz /logs/artifacts/submission.tar.gz && python3 /tests/grade.py'


def hand_in_of(attempt):
    """The archive an attempt handed in, as the collect hook packed it."""
    return next(Path(attempt['trial_dir']).glob('artifacts/**/submission.tar.gz'))


def snapshots_of(run_dir):
    """label -> (seconds, patch bytes) of a run's one attempt, in time order, without its final snapshot."""
    attempts = [json.loads(x) for x in (run_dir / 'attempts.jsonl').read_text(encoding='utf-8').splitlines() if x]
    if len(attempts) != 1:
        raise ValueError('%s has %d attempts' % (run_dir, len(attempts)))
    rows = {s['label']: s for s in attempts[0].get('snapshots') or [] if s.get('exit') == 0 and s['label'] != 'final'}
    archive = Path(attempts[0]['trial_dir']) / 'agent' / 'snapshots.tgz'
    out = {}
    with tarfile.open(archive) as tar:
        for member in tar:
            label = Path(member.name).stem
            if member.isfile() and member.name.endswith('.patch') and label in rows:
                out[label] = (rows[label]['at_seconds'], tar.extractfile(member).read())
    return dict(sorted(out.items(), key=lambda x: x[1][0])), attempts[0]


def grade(task_dir, patch, out, timeout=14400):
    """One snapshot (its patch), or a hand-in (the path of its archive), in a fresh container; returns reward.json's
    content, or {'error': ...}."""
    task = tomllib.loads((task_dir / 'task.toml').read_text(encoding='utf-8'))
    env = task['verifier']['environment']
    out.mkdir(parents=True, exist_ok=True)
    if isinstance(patch, bytes):
        (out / 'snapshot.patch').write_bytes(patch)
        source, command = '%s:/snapshot.patch:ro' % (out / 'snapshot.patch').resolve().as_posix(), PREPARE
    else:
        source, command = '%s:/hand-in.tar.gz:ro' % patch.resolve().as_posix(), AGAIN
    name = 'orgbench-snapshot-%s-%s' % (task_dir.name, secrets.token_hex(4))
    settings = [x for k, v in (task['verifier'].get('env') or {}).items() for x in ('-e', '%s=%s' % (k, v))]
    code, _, err = admission.docker(
        ['run', '--name', name, '--network', 'none', '--cpus', str(env['cpus']), '--memory', '%dm' % env['memory_mb'],
         '--user', 'root', *settings, '-v', '%s:/tests:ro' % (task_dir / 'tests').resolve().as_posix(),
         '-v', source, '--entrypoint', 'bash', env['docker_image'], '-c', command], timeout)
    for file in ('reward.json', 'report.json', 'results.json', 'compile.log'):
        admission.docker(['cp', '%s:/logs/verifier/%s' % (name, file), str(out / file)], 120)
    admission.docker(['rm', '-f', name], 120)
    if (out / 'reward.json').exists():
        return json.loads((out / 'reward.json').read_text(encoding='utf-8'))
    return {'error': 'exit %s: %s' % (code, err.strip()[-300:])}


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('task_dir', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('runs', nargs='+', type=Path)
    parser.add_argument('--workers', type=int, default=2)
    parser.add_argument('--floor-gib', type=float, default=160)
    parser.add_argument('--every', type=int, default=1, help='grade every n-th snapshot')
    parser.add_argument('--hand-in', action='store_true', help='grade the hand-in again, too')
    args = parser.parse_args(argv[1:])
    args.out.mkdir(parents=True, exist_ok=True)
    enough, free = admission.Run(args.out, args.floor_gib).disk_ok()
    if not enough:
        raise SystemExit('free space below the floor: %s' % free)
    with concurrent.futures.ThreadPoolExecutor(args.workers) as pool:
        for run_dir in args.runs:
            found, attempt = snapshots_of(run_dir)
            jobs, last = {}, None
            for label, (seconds, patch) in list(found.items())[args.every - 1::args.every]:
                folder = args.out / run_dir.name / label
                if patch == last:
                    jobs[label] = (seconds, None)
                elif (folder / 'reward.json').exists():
                    jobs[label] = (seconds, json.loads((folder / 'reward.json').read_text(encoding='utf-8')))
                else:
                    jobs[label] = (seconds, pool.submit(grade, args.task_dir, patch, folder))
                last = patch
            again = None
            if args.hand_in:
                folder = args.out / run_dir.name / 'hand-in'
                again = json.loads((folder / 'reward.json').read_text(encoding='utf-8')) if (folder / 'reward.json').exists() \
                    else pool.submit(grade, args.task_dir, hand_in_of(attempt), folder)
            curve, before = [], None
            for label, (seconds, job) in jobs.items():
                row = before if job is None else job if isinstance(job, dict) else job.result()
                before = row
                curve.append({'label': label, 'at_seconds': seconds, 'same_as_before': job is None, **row})
            own = attempt.get('rewards') or {}
            curve.append({'label': 'hand-in', 'at_seconds': attempt.get('seconds'), **own} if again is None else
                         {'label': 'hand-in', 'at_seconds': attempt.get('seconds'), 'graded_in_the_run': own.get('pass_rate'),
                          **(again if isinstance(again, dict) else again.result())})
            (args.out / run_dir.name).mkdir(exist_ok=True)
            (args.out / run_dir.name / 'curve.json').write_text(json.dumps(curve, indent=1) + '\n', encoding='utf-8')
            print('%-28s %s' % (run_dir.name, '  '.join('%d min %s' % (
                round((c['at_seconds'] or 0) / 60), 'error' if c.get('pass_rate') is None else '%.1f %%' % (
                    100 * c['pass_rate'])) for c in curve)), flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
