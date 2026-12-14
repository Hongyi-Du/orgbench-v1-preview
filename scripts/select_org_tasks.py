"""Which admitted tasks suit an organization: a fixed rule on the figures of scripts/part_check.py (evaluator side).

The rule was written on 2026-12-11 before the figures of the 55 LoLBench candidates existed. A task suits an
organization when it is large enough, has several parts of some size, and needs everybody's work for one result:
  size         at least MIN_LINES changed code lines in the reference solution;
  balance      at least MIN_PARTS parts hold 5 % of them, and no part holds more than MAX_LARGEST;
  measured     at least MIN_PARTS parts are needed by a fail-to-pass test, so that work on them shows in the score;
  cooperation  at least MIN_SHARED of the tests need two or more parts, or at least MIN_SHARED of the changed lines lie
               in files of two or more parts.
A program to rebuild (scripts/program_parts.py; its size was filtered beforehand) has no reference solution to measure,
so there the shares are those of the hidden tests: at least MIN_PARTS parts are what 5 % of the tests mainly test, none
is for more than MAX_LARGEST, at most MAX_OUTSIDE of the tests belong to no part, and at least MIN_SHARED need a second
part. Written on 2026-12-12 before any of its figures but bedtools2's existed.
Two readings must agree; when they do not, the majority of three decides (run part_check.py with --reads 3).

Usage: python -I -S -B -X utf8 scripts/select_org_tasks.py PARTS_DIR OUT.json [--admission admission-dynamic.jsonl ...]
"""
import argparse
import json
import sys
from pathlib import Path

MIN_LINES, MIN_PARTS, MAX_LARGEST, MIN_SHARED, MAX_OUTSIDE = 1000, 3, 0.60, 0.20, 0.10


def verdict(row):
    """The names of the conditions a reading fails; an empty list means it suits an organization."""
    failed = []
    if 'code_lines' not in row:             # a program to rebuild
        if row['parts_with_tests'] < MIN_PARTS or row['largest_part'] > MAX_LARGEST:
            failed.append('balance')
        if row['outside_the_list'] > MAX_OUTSIDE:
            failed.append('measured')
        if row['cross_tests'] < MIN_SHARED:
            failed.append('cooperation')
        return failed
    if row['code_lines'] < MIN_LINES:
        failed.append('size')
    if row['parts_with_code'] < MIN_PARTS or row['largest_part'] > MAX_LARGEST:
        failed.append('balance')
    if row['parts_with_tests'] < MIN_PARTS:
        failed.append('measured')
    if max(row['cross_tests'], row['shared_lines']) < MIN_SHARED:
        failed.append('cooperation')
    return failed


def decide(readings):
    """(suits, failed conditions of the deciding side, needs a third reading)"""
    verdicts = [verdict(r) for r in readings]
    good = sum(not v for v in verdicts)
    if len(verdicts) < 2 or (len(verdicts) == 2 and good == 1):
        return None, sorted({f for v in verdicts for f in v}), True
    suits = good * 2 > len(verdicts)
    return suits, [] if suits else sorted({f for v in verdicts for f in v}), False


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('parts_dir')
    parser.add_argument('out')
    parser.add_argument('--admission', nargs='*', default=[])
    args = parser.parse_args(argv[1:])
    admitted = {}
    for path in args.admission:
        for line in Path(path).read_text(encoding='utf-8').splitlines():
            row = json.loads(line)
            admitted[row['task']] = row.get('pass')
    rows = []
    for path in sorted(Path(args.parts_dir).glob('*/check.json')):
        check = json.loads(path.read_text(encoding='utf-8'))
        suits, failed, third = decide(check['readings'])
        rows.append({'task': check['task'], 'parts': check['parts'], 'suits': suits, 'failed': failed,
                     'needs_third_reading': third, 'admitted': admitted.get(check['task'], 'not run'),
                     'readings': [{k: r[k] for k in ('code_lines', 'code_files', 'largest_part', 'parts_with_code',
                                                     'parts_with_tests', 'shared_lines', 'cross_tests', 'tests_read',
                                                     'outside_the_list') if k in r} for r in check['readings']]})
    rule = {'min_lines': MIN_LINES, 'min_parts': MIN_PARTS, 'max_largest': MAX_LARGEST, 'min_shared': MIN_SHARED}
    Path(args.out).write_text(json.dumps({'rule': rule, 'tasks': rows}, indent=1) + '\n', encoding='utf-8')
    for r in sorted(rows, key=lambda r: (str(r['suits']), r['task'])):
        first = r['readings'][0] if r['readings'] else {}
        print('%-15s %-5s %-28s admitted %-7s %5s lines %3s files, largest %s, code parts %s, test parts %s, shared %s, '
              'cross %s of %s' % (r['task'], r['suits'], ','.join(r['failed']) or '-', r['admitted'],
                                  first.get('code_lines'), first.get('code_files'), first.get('largest_part'),
                                  first.get('parts_with_code'), first.get('parts_with_tests'), first.get('shared_lines'),
                                  first.get('cross_tests'), first.get('tests_read')))
    print('suit %d, do not suit %d, undecided %d' % (sum(r['suits'] is True for r in rows),
                                                     sum(r['suits'] is False for r in rows),
                                                     sum(r['suits'] is None for r in rows)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
