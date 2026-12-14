"""Grade a patch with a ported LoLBench task's own grader and keep the raw test output.

Evaluator side only: it mounts the hidden tests and the reference solution, and its output must never reach a member.

The benchmark's report says PASSED, FAILED or ERROR for every test; the compile errors and stack traces behind it stay
in the container. This script runs the same entry point (/tests/test.sh) in the task's pinned verifier image, offline
and with the task's CPU and memory limits, and copies the logs out. It grades one of
  --patch FILE               a member's hand-in (artifacts/logs/artifacts/solution.patch of a trial);
  --reference                the reference solution;
  --reference --without FILE the reference solution without its changes to the files listed in FILE (one path per
                             line): the score of a finished tree that lacks one piece of work.

Usage: python -I -S -B -X utf8 scripts/regrade.py TASK_DIR OUT_DIR (--patch FILE | --reference [--without FILE])
       [--floor-gib 160] [--timeout 7200] [--after COMMAND]
--after runs a shell command in the same container once the grader is done (the graded tree and its build are still
there) and keeps its output in after.txt, for questions the grader's own logs do not answer. A missing image is pulled and stays. Writes into OUT_DIR (which must not exist yet): graded.patch, report.json (counts, rewards, seconds), the grader's own
files and raw logs under raw/, and errors.txt (the compile and import errors found in them, each once).
"""
import argparse
import json
import re
import secrets
import subprocess
import sys
import time
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import admission_dynamic as admission  # noqa: E402  (pulling a pinned image)

COLLECT = ('mkdir -p /raw && for f in /workspace/.*.log /tmp/*.log /tmp/*.err /tmp/*.json /out/* /logs/verifier/*; do '
           '[ -f "$f" ] && cp "$f" /raw/; done; chmod -R a+r /raw; ls /raw')


def split_patch(text):
    """The patch as a list of (old path, new path, text), one entry per changed file."""
    starts = [m.start() for m in re.finditer(r'^diff --git ', text, re.M)]
    out = []
    for start, end in zip(starts, starts[1:] + [len(text)]):
        piece = text[start:end]
        old, _, new = piece.split('\n', 1)[0][len('diff --git a/'):].partition(' b/')
        out.append((old, new, piece))
    return out


def without_files(text, paths):
    """The patch without its changes to `paths`, and the paths it does not hold."""
    paths, pieces = set(paths), split_patch(text)
    held = {p for old, new, _ in pieces for p in (old, new)}
    return ''.join(piece for old, new, piece in pieces if not {old, new} & paths), sorted(paths - held)


def error_lines(text):
    """The compile and import errors in one raw log: `go test -json` build output, Maven, pytest, rustc, gcc."""
    found = []
    for line in text.splitlines():
        if line.startswith('{'):
            try:
                event = json.loads(line)
            except ValueError:
                event = {}
            output = str(event.get('Output') or '').strip()
            if event.get('Action') == 'build-output' and output and not output.startswith('#'):
                found.append(output)
            continue
        line = line.strip()
        if re.match(r'(\S+\.\w+:\d+:\d+: |\[ERROR\] .*\.java:\[|\[ERROR\]\s+(symbol|location):|E\s+\w*(Error|Exception)\b|ImportError|'
                    r'ModuleNotFoundError|error(\[E\d+\])?:|.*: error: )', line):
            found.append(line)
    return list(dict.fromkeys(found))


def docker(*args, timeout=600):
    return subprocess.run(['docker', *args], capture_output=True, text=True, encoding='utf-8', errors='replace',
                          timeout=timeout)


def grade(task_dir, out, patch, timeout, after=None):
    task = tomllib.loads((task_dir / 'task.toml').read_text(encoding='utf-8'))
    env = {**task['environment'], **task['verifier'].get('environment', {})}
    name = 'orgbench-regrade-%s-%s' % (task_dir.name.lower(), secrets.token_hex(4))
    mounts = {'tests': '/tests', 'tests/private': '/opt/lolbench/private', 'solution': '/solution'}
    started = time.time()
    run = docker('run', '-d', '--name', name, '--network', 'none', '--cpus', str(env['cpus']),
                 '--memory', '%dm' % env['memory_mb'], '--user', 'root', '--entrypoint', 'sleep',
                 *[x for src, dst in mounts.items() for x in ('-v', '%s:%s:ro' % ((task_dir / src).as_posix(), dst))],
                 env['docker_image'], 'infinity')
    if run.returncode:
        raise SystemExit('docker run failed: ' + run.stderr.strip())
    try:
        docker('exec', name, 'mkdir', '-p', '/logs/artifacts')
        copied = docker('cp', str(patch), name + ':/logs/artifacts/solution.patch')
        settings = {'LOLBENCH_MODE': 'eval', **(task['verifier'].get('env') or {})}
        graded = docker('exec', *[x for k, v in settings.items() for x in ('-e', '%s=%s' % (k, v))], name,
                        'bash', '/tests/test.sh', timeout=timeout)
        (out / 'test-stdout.txt').write_text(graded.stdout + graded.stderr, encoding='utf-8')
        docker('exec', name, 'bash', '-c', COLLECT)
        docker('cp', name + ':/raw/.', str(out / 'raw'))
        if after:
            done = docker('exec', name, 'bash', '-c', after, timeout=timeout)
            (out / 'after.txt').write_text('$ %s\n%s%s\nexit %s\n' % (after, done.stdout, done.stderr, done.returncode),
                                           encoding='utf-8')
    finally:
        docker('rm', '-f', name)
    read = lambda n: json.loads((out / 'raw' / n).read_text(encoding='utf-8')) if (out / 'raw' / n).exists() else None
    agent = read('agent_report.json') or {}
    return {'task': task_dir.name, 'copied': copied.returncode == 0, 'exit': graded.returncode,
            'rewards': read('reward.json'), 'build': agent.get('build'), 'f2p': agent.get('f2p'),
            'p2p': agent.get('p2p'), 'seconds': round(time.time() - started, 1)}


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('task_dir', type=Path)
    parser.add_argument('out', type=Path)
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument('--patch', type=Path)
    what.add_argument('--reference', action='store_true')
    parser.add_argument('--without', type=Path)
    parser.add_argument('--floor-gib', type=float, default=160)
    parser.add_argument('--timeout', type=int, default=7200)
    parser.add_argument('--after')
    args = parser.parse_args(argv[1:])
    if args.without and not args.reference:
        parser.error('--without needs --reference')
    task_dir = args.task_dir.resolve()
    source = args.patch or task_dir / 'solution' / 'solution.patch'
    data, left_out = source.read_bytes(), []
    if args.without:
        left_out = [x.strip() for x in args.without.read_text(encoding='utf-8').splitlines() if x.strip()]
        text, unknown = without_files(data.decode('utf-8', 'surrogateescape'), left_out)
        if unknown:
            raise SystemExit('not in the reference solution: %s' % ', '.join(unknown))
        data = text.encode('utf-8', 'surrogateescape')
    args.out.mkdir(parents=True)
    run = admission.Run(args.out, args.floor_gib)
    enough, free = run.disk_ok()
    image = tomllib.loads((task_dir / 'task.toml').read_text(encoding='utf-8'))['verifier']['environment']['docker_image']
    error = admission.ensure_image(run, image)[1] if enough else 'free space below the floor: %s' % free
    if error:
        raise SystemExit(error)
    patch = args.out / 'graded.patch'
    patch.write_bytes(data)
    report = dict(grade(task_dir, args.out, patch, args.timeout, args.after), source=source.as_posix(), left_out=left_out)
    errors = []
    for log in sorted((args.out / 'raw').glob('*')) if (args.out / 'raw').is_dir() else []:
        errors += error_lines(log.read_text(encoding='utf-8', errors='replace'))
    (args.out / 'errors.txt').write_text('\n'.join(dict.fromkeys(errors)) + '\n', encoding='utf-8')
    report['error_lines'] = len(set(errors))
    (args.out / 'report.json').write_text(json.dumps(report, indent=1) + '\n', encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k != 'left_out'}))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
