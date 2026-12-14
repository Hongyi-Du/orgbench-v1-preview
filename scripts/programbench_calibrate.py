"""Leave out the ProgramBench tests that the original program itself does not pass here (evaluator side).

The benchmark drops tests that its reference fails ("gold_fail") or passes only sometimes ("gold_flaky"), measured on
its own machines. A few more depend on the machine: mdbook's tests of `clean` expect the size of a directory entry,
which differs between file systems. No rebuilt program could pass them here, so they are not graded here.

For each task, reads the per-test results of every reference run of an admission folder (admission_dynamic.py with
--oracle-ve ORGBENCH_REFERENCE=1) and adds the tests that did not pass in every run to the task's tests/tests.json, as
"ignored_here" and in "ignored". A task whose original program passes less than --least of the benchmark's tests is
left as it is and reported: its environment does not fit this machine.

Usage: python -I -S -B -X utf8 scripts/programbench_calibrate.py PORTED_DIR ADMISSION_DIR [ADMISSION_DIR ...] --tasks NAME ...
       [--least 0.95]
Prints one line per task and writes PORTED_DIR/<task>/tests/calibration.json. Run the admission again afterwards: the
original program must then get full marks.
"""
import argparse
import json
import re
import sys
from pathlib import Path


def reference_results(folders, task):
    """The per-test results of every reference run of a task: [{group: {test: status}}]."""
    out = []
    for folder in folders:
        for path in sorted(Path(folder).glob('jobs/*-%s-oracle-*/*/verifier/results.json' % task)):
            report = json.loads((path.parent / 'report.json').read_text(encoding='utf-8'))
            if report.get('reference_run') and report.get('build') == 'ok':
                out.append(json.loads(path.read_text(encoding='utf-8')))
    return out


def not_passed(groups, runs):
    """group -> the counted tests that did not pass in every run."""
    out = {}
    for group, listed in groups.items():
        counted = [t for t in dict.fromkeys(listed['tests']) if t not in set(listed['ignored'])]
        bad = [t for t in counted if any((run.get(group) or {}).get(t) != 'passed' for run in runs)]
        if bad:
            out[group] = bad
    return out


def counted(groups):
    return sum(len(set(g['tests']) - set(g['ignored'])) for g in groups.values())


def calibrate(task_dir, folders, least):
    path = task_dir / 'tests' / 'tests.json'
    listed = json.loads(path.read_text(encoding='utf-8'))
    runs = reference_results(folders, task_dir.name)
    if not runs:
        return {'task': task_dir.name, 'runs': 0, 'fits': None}
    before = counted(listed['groups']) + sum(len(g.get('ignored_here') or []) for g in listed['groups'].values())
    bad = not_passed(listed['groups'], runs)
    dropped = sum(map(len, bad.values())) + sum(len(g.get('ignored_here') or []) for g in listed['groups'].values())
    row = {'task': task_dir.name, 'runs': len(runs), 'tests': before, 'left_out': dropped,
           'share_passed': round(1 - dropped / before, 4), 'fits': 1 - dropped / before >= least}
    if row['fits'] and bad:
        for group, tests in bad.items():
            listed['groups'][group]['ignored'] += tests
            listed['groups'][group]['ignored_here'] = (listed['groups'][group].get('ignored_here') or []) + tests
        path.write_text(json.dumps(listed, indent=0) + '\n', encoding='utf-8', newline='\n')
        toml = task_dir / 'task.toml'
        text = toml.read_text(encoding='utf-8')
        toml.write_text(re.sub(r'(?m)^tests = \d+$', 'tests = %d' % counted(listed['groups']), text, count=1),
                        encoding='utf-8', newline='\n')
    (task_dir / 'tests' / 'calibration.json').write_text(json.dumps(dict(row, not_passed=bad), indent=1) + '\n',
                                                         encoding='utf-8')
    return row


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('ported', type=Path)
    parser.add_argument('admission', nargs='+')
    parser.add_argument('--tasks', nargs='+', required=True)
    parser.add_argument('--least', type=float, default=0.95)
    args = parser.parse_args(argv[1:])
    rows = [calibrate(args.ported / t, args.admission, args.least) for t in args.tasks]
    for r in rows:
        print('%-22s %s' % (r['task'], 'no reference run' if not r['runs'] else
                            '%d runs; the original program passes %.2f %% of %d tests; %d left out; %s' % (
                                r['runs'], 100 * r['share_passed'], r['tests'], r['left_out'],
                                'fits' if r['fits'] else 'DOES NOT FIT this machine')))
    return 0 if all(r['fits'] for r in rows) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
