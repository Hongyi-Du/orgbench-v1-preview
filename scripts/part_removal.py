"""Measure which parts each fail-to-pass test needs: grade the reference solution with one part's files taken out
(evaluator side only; no model). scripts/part_check.py asks a model which parts a test needs; this runs the tests.

For every part of a task's list, the files of the reference patch whose largest share belongs to that part (a reading
of part_check.py, default the first) are left out, and the task's own grader runs on the rest, offline, in a fresh
container. A test "needs" a part when it passes with the whole reference and no longer passes without the part. Files
shared by several parts go with their largest share, so a part that only adds to other parts' files is not taken out
completely and its need is underestimated. Per task:
  cross_tests       share of the fail-to-pass tests that need two or more parts;
  cross_reading     the same share as the model read it;
  needs             test -> parts; parts_needed: part -> number of tests that need it;
  build_broken      parts without which nothing builds (every test fails, also those that passed before the change).

Usage: python -I -S -B -X utf8 scripts/part_removal.py TASKS_DIR PARTS_DIR OUT_DIR --tasks NAME [NAME ...]
       [--reading 1] [--floor-gib 160] [--keep-image NAME ...]
Writes OUT_DIR/<task>/part-<n>/ (regrade.py's report and the grader's files) and OUT_DIR/<task>/measured.json; parts
and tasks already done are skipped. An image that this run pulled is removed again unless kept.
"""
import argparse
import json
import shutil
import sys
import tomllib
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import admission_dynamic as admission  # noqa: E402
import regrade  # noqa: E402


class Run(admission.Run):
    def say(self, text):
        line = '%s %s' % (admission.iso(), text)
        print(line, flush=True)
        with open(self.out / 'part-removal.log', 'a', encoding='utf-8') as f:
            f.write(line + '\n')


def files_of_parts(answer, parts):
    """part number -> the files whose largest share belongs to it (the lower number on a tie)."""
    out = {n: [] for n in range(1, parts + 1)}
    for path, shares in (answer.get('files') or {}).items():
        known = {int(k): float(v) for k, v in shares.items() if str(k).isdigit() and 1 <= int(k) <= parts and float(v) > 0}
        if known:
            out[min(known, key=lambda n: (-known[n], n))].append(path)
    return out


def measured(passed, tests, reading):
    """The figures from {part: set of tests that pass without it}. passed[0] is the whole reference, when graded."""
    base = passed.get(0, set(tests))
    needs = {t: sorted(n for n in passed if n and t not in passed[n]) for t in tests if t in base}
    told = {t: {int(x) for x in reading.get(t) or []} for t in needs}
    agree = [set(needs[t]) == told[t] for t in needs]
    return {'tests': len(needs), 'cross_tests': round(sum(len(n) > 1 for n in needs.values()) / max(1, len(needs)), 3),
            'cross_reading': round(sum(len(told[t]) > 1 for t in needs) / max(1, len(needs)), 3),
            'same_parts_as_read': round(sum(agree) / max(1, len(agree)), 3),
            'parts_needed': {n: sum(n in x for x in needs.values()) for n in passed if n}, 'needs': needs}


def statuses(folder):
    """(fail-to-pass tests that passed, all of them, did any pass-to-pass test pass) of one graded run."""
    path = folder / 'raw' / 'grader_report.json'
    if not path.exists():
        return set(), set(), False
    report = json.loads(path.read_text(encoding='utf-8'))
    every = {t for tests in report['f2p'].values() for t in tests}
    return set(report['f2p'].get('PASSED') or []), every, bool(report['p2p'].get('PASSED'))


def one_task(run, task_dir, parts_dir, reading, keep):
    out = run.out / task_dir.name
    if (out / 'measured.json').exists():
        return None
    parts = len(json.loads((parts_dir / 'parts.json').read_text(encoding='utf-8'))['parts'])
    answer = json.loads((parts_dir / ('check-%d' % reading) / 'answer.json').read_text(encoding='utf-8'))
    image = tomllib.loads((task_dir / 'task.toml').read_text(encoding='utf-8'))['verifier']['environment']['docker_image']
    pulled, error = admission.ensure_image(run, image)
    if error:
        return error
    reference = (task_dir / 'solution' / 'solution.patch').read_bytes().decode('utf-8', 'surrogateescape')
    held = {p for old, new, _ in regrade.split_patch(reference) for p in (old, new)}
    files, seconds = files_of_parts(answer, parts), {}
    for number in range(0, parts + 1):          # 0: the whole reference, so that a flaky test is seen
        folder = out / ('part-%d' % number)
        if (folder / 'report.json').exists():
            continue
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        taken = [p for p in files.get(number, []) if p in held]
        if number and not taken:
            (folder / 'report.json').write_text(json.dumps({'left_out': []}) + '\n', encoding='utf-8')
            continue
        patch = folder / 'graded.patch'
        patch.write_bytes(regrade.without_files(reference, taken)[0].encode('utf-8', 'surrogateescape'))
        report = dict(regrade.grade(task_dir.resolve(), folder, patch, 7200), left_out=taken)
        (folder / 'report.json').write_text(json.dumps(report, indent=1) + '\n', encoding='utf-8')
        run.say('%s without part %d (%d files): f2p %s, p2p %s, %s s' % (
            task_dir.name, number, len(taken), (report['f2p'] or {}).get('passed'), (report['p2p'] or {}).get('passed'),
            report['seconds']))
    if pulled and not keep:
        admission.docker(['image', 'rm', image], 600)
    _, tests, _ = statuses(out / 'part-0')
    passed, broken, empty = {}, [], []
    for number in range(0, parts + 1):
        folder = out / ('part-%d' % number)
        report = json.loads((folder / 'report.json').read_text(encoding='utf-8'))
        seconds[number] = report.get('seconds')
        if number and not report['left_out']:
            empty.append(number)
            passed[number] = statuses(out / 'part-0')[0]
            continue
        passed[number], _, any_old = statuses(folder)
        if number and not any_old:
            broken.append(number)
    row = measured(passed, sorted(tests), answer.get('tests') or {})
    row.update(task=task_dir.name, parts=parts, reading=reading, build_broken=broken, parts_without_own_files=empty,
               seconds=seconds, files_per_part={n: len(v) for n, v in files.items()})
    (out / 'measured.json').write_text(json.dumps(row, indent=1) + '\n', encoding='utf-8')
    run.say('%s: %d tests, need two or more parts: measured %.0f %%, read %.0f %%; tests per part %s; breaks the build: %s' % (
        task_dir.name, row['tests'], 100 * row['cross_tests'], 100 * row['cross_reading'], row['parts_needed'],
        broken or 'none'))
    return None


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('tasks_dir', type=Path)
    parser.add_argument('parts_dir', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--tasks', nargs='+', required=True)
    parser.add_argument('--reading', type=int, default=1)
    parser.add_argument('--floor-gib', type=float, default=160)
    parser.add_argument('--keep-image', action='append', default=[])
    args = parser.parse_args(argv[1:])
    args.out.mkdir(parents=True, exist_ok=True)
    run, failed = Run(args.out, args.floor_gib), []
    for name in args.tasks:
        error = one_task(run, args.tasks_dir / name, args.parts_dir / name, args.reading, name in args.keep_image)
        if error:
            run.say('%s FAILED: %s' % (name, error))
            failed.append(name)
    run.say('done; failed: %s' % (failed or 'none'))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
