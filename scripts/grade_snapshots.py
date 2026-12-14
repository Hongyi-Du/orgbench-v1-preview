"""Grade the code snapshots of finished OrgAgent trials (score over time), with no model.

For every trial under RUN_DIR that has agent/snapshots.tgz (OrgAgent with --snapshot-every), this unpacks the
patches, picks the snapshots nearest to every EVERY seconds plus the final one, and grades each in its own fresh Harbor
trial with PatchAgent (orgbench_preview/agents/patch.py: apply the patch to the task start, let the verifier grade).
Writes RUN_DIR/snapshot-grades/<trial>/curve.json and curve.csv: seconds into the attempt, reward, retained points,
whether the patch applied, and the trial's own reward next to the final snapshot's grade (they should be equal).
The patch is applied in the task's working directory (task.toml, environment.workdir; /app when it names none). A
snapshot equal to one that is already graded gets that grade ("same_as").

One grading trial at a time; each one first checks that the disks keep at least --floor GiB free and that no other
container runs (--exclusive). Usage:
    python scripts/grade_snapshots.py RUN_DIR --task TASK_DIR
        [--every 600] [--floor 128] [--exclusive] [--list]
"""
import argparse
import csv
import json
import shutil
import subprocess
import sys
import tarfile
import time
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from orgbench_preview import harbor_io  # noqa: E402

PATCH_AGENT = 'orgbench_preview.agents.patch:PatchAgent'


def trials(run_dir: Path):
    for tgz in sorted(run_dir.glob('**/agent/snapshots.tgz')):
        yield tgz.parent.parent, tgz


def unpack(tgz: Path) -> Path:
    target = tgz.parent / 'snapshots'
    if not target.exists():
        target.mkdir()
        with tarfile.open(tgz) as archive:
            archive.extractall(target, filter='data')
    return target


def pick(folder: Path, every: int) -> list[tuple[str, Path]]:
    """The snapshot nearest to each multiple of EVERY seconds (each at most once), then the final one."""
    numbered = sorted((int(p.stem), p) for p in folder.glob('*.patch') if p.stem.isdigit())
    chosen: list[tuple[str, Path]] = []
    if numbered:
        mark = every
        while mark <= numbered[-1][0] + every / 2:
            seconds, path = min(numbered, key=lambda item: abs(item[0] - mark))
            if (str(seconds), path) not in chosen:
                chosen.append((str(seconds), path))
            mark += every
    final = folder / 'final.patch'
    if final.exists():
        chosen.append(('final', final))
    return chosen


def patch_options(task: str, patch: Path) -> dict:
    """PatchAgent's options for one snapshot: the patch, and the folder it was made in when the task names one."""
    toml = tomllib.loads((Path(task) / 'task.toml').read_text(encoding='utf-8'))
    workdir = (toml.get('environment') or {}).get('workdir')
    return {'patch': patch.resolve().as_posix(), **({'workdir': workdir} if workdir else {})}


def graded_before(rows: list[dict], patches: dict[str, Path], patch: Path) -> dict | None:
    """The row of a graded snapshot with the same content, if there is one."""
    content = patch.read_bytes()
    return next((r for r in rows if r['label'] in patches and r.get('exception') is None
                 and patches[r['label']].read_bytes() == content), None)


def trial_reward(trial: Path):
    data = json.loads((trial / 'result.json').read_text(encoding='utf-8'))
    return ((data.get('verifier_result') or {}).get('rewards')) or {}


def free_gib() -> dict:
    return {d: shutil.disk_usage(d).free / 2 ** 30 for d in sorted({Path.home().anchor, ROOT.anchor})}


def others_running() -> list[str]:
    out = subprocess.run(['docker', 'ps', '--format', '{{.Names}}'], capture_output=True, text=True, timeout=60)
    return out.stdout.split()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('run_dir')
    parser.add_argument('--task', required=True)
    parser.add_argument('--every', type=int, default=600)
    parser.add_argument('--floor', type=float, default=128)
    parser.add_argument('--exclusive', action='store_true')
    parser.add_argument('--list', action='store_true', help='only list what would be graded')
    args = parser.parse_args(argv)
    run_dir = Path(args.run_dir).resolve()
    print('grading log: %s' % (run_dir / 'snapshot-grades'), flush=True)
    for trial, tgz in trials(run_dir):
        folder = unpack(tgz)
        chosen = pick(folder, args.every)
        own = trial_reward(trial)
        out_dir = run_dir / 'snapshot-grades' / trial.name
        out_dir.mkdir(parents=True, exist_ok=True)
        print('%s: %d snapshots chosen, trial reward %s' % (trial.name, len(chosen), own.get('reward')), flush=True)
        if args.list:
            print('  ' + ' '.join(label for label, _ in chosen))
            continue
        curve_path = out_dir / 'curve.json'
        rows = json.loads(curve_path.read_text(encoding='utf-8')) if curve_path.exists() else []
        done = {r['label'] for r in rows}
        for label, patch in chosen:
            if label in done:
                continue
            same = graded_before(rows, dict(chosen), patch)
            if same:
                rows.append(dict(same, label=label, seconds=None if label == 'final' else int(label), same_as=same['label']))
                curve_path.write_text(json.dumps(rows, indent=1), encoding='utf-8')
                print('  %s: the same as %s, reward %s' % (label, same['label'], same['reward']), flush=True)
                continue
            low = {d: round(v, 1) for d, v in free_gib().items() if v < args.floor}
            if low:
                print('stopped: free space below %s GiB: %s' % (args.floor, low), flush=True)
                return 3
            if args.exclusive and others_running():
                print('stopped: other containers are running: %s' % others_running(), flush=True)
                return 4
            began = time.time()
            result = harbor_io.run_trial(args.task, out_dir / 'harbor', 'snap-%s' % label, PATCH_AGENT, None,
                                         patch_options(args.task, patch), log_path=out_dir / ('%s.log' % label))
            meta = ((result.get('agent_metadata') or {}).get('orgbench_preview_patch')) or {}
            rewards = result.get('rewards') or {}
            rows.append({'label': label, 'seconds': None if label == 'final' else int(label),
                         'patch_bytes': patch.stat().st_size, 'applied': meta.get('applied'),
                         'reward': result.get('reward'), 'retained_earned': rewards.get('retained_earned'),
                         'retained_total': rewards.get('retained_total'), 'phases': result.get('phases'), 'rewards': rewards,
                         'exception': result.get('exception'), 'grading_seconds': round(time.time() - began, 1)})
            curve_path.write_text(json.dumps(rows, indent=1), encoding='utf-8')
            print('  %s: reward %s retained %s/%s applied %s (%.0f s)' % (
                label, result.get('reward'), rewards.get('retained_earned'), rewards.get('retained_total'),
                meta.get('applied'), time.time() - began), flush=True)
        final = next((r for r in rows if r['label'] == 'final'), None)
        summary = {'trial': trial.as_posix(), 'trial_reward': own.get('reward'),
                   'trial_retained_earned': own.get('retained_earned'),
                   'final_snapshot_reward': final and final['reward'],
                   'final_matches_trial': bool(final) and final['reward'] == own.get('reward')}
        (out_dir / 'summary.json').write_text(json.dumps(summary, indent=1), encoding='utf-8')
        with (out_dir / 'curve.csv').open('w', newline='', encoding='utf-8') as handle:
            writer = csv.writer(handle)
            writer.writerow(['label', 'seconds', 'reward', 'retained_earned', 'retained_total', 'applied'])
            for r in rows:
                writer.writerow([r['label'], r['seconds'], r['reward'], r['retained_earned'], r['retained_total'],
                                 r['applied']])
        print('  final snapshot %s vs trial %s: %s' % (summary['final_snapshot_reward'], summary['trial_reward'],
                                                        'equal' if summary['final_matches_trial'] else 'DIFFERENT'),
              flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
