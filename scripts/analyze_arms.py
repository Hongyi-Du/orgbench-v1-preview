"""Compare the arms of a run_plan.py run as its plan says; written before the first block of pb-arms-01 ran.

Unit: the task (block). For each primary pair (arm, baseline) the mean over the blocks of the score difference, an exact
two-sided sign-flip test (all 2^n sign patterns of the differences), Holm's correction over the primary pairs, and a 95 %
bootstrap interval of the mean. A hand-in that does not compile counts with its score, 0. Beside it: the same without the
blocks where one of the two did not compile, every other pair as description, and how the members worked (program_report:
writes over another member's file, commands, list price). With --allow-partial it also runs on an unfinished plan and
says so in the first line; the primary test is meant for the complete plan only.

With --curves there is a second outcome: the mean pass rate over the attempt, from the snapshots of every five minutes
(grade_program_snapshots.py) and the hand-in. Scores level off before the limit, so two organizations can end at the same
score although one was there ten minutes earlier; this outcome sees it. Holm's correction then runs over the primary
pairs of both outcomes. With --regraded the score at the end is the hand-in's grade in the curves as well
(grade_program_snapshots.py --hand-in): during a run the graders of a block work side by side and can starve each other.

Usage: python -I -S -B -X utf8 scripts/analyze_arms.py OUT_DIR [--primary plan:flat rules:flat] [--curves CURVES_DIR
       [--regraded]] [--tasks TASKS_DIR] [--parts PARTS_DIR] [--allow-partial]
Writes OUT_DIR/analysis.json and prints Markdown.
"""
import argparse
import itertools
import json
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def sign_flip(differences):
    """Two-sided exact p: the share of sign patterns whose mean is at least as far from 0 as the observed one."""
    values = [d for d in differences if d]
    if not values:
        return 1.0
    seen = abs(sum(values))
    hits = sum(abs(sum(s * v for s, v in zip(signs, values))) >= seen - 1e-12
               for signs in itertools.product((1, -1), repeat=len(values)))
    return hits / 2 ** len(values)


def holm(ps):
    """Holm's adjusted p values, in the order given."""
    order = sorted(range(len(ps)), key=lambda i: ps[i])
    out, last = [None] * len(ps), 0.0
    for rank, i in enumerate(order):
        last = max(last, min(1.0, (len(ps) - rank) * ps[i]))
        out[i] = last
    return out


def interval(values, draws=10000, seed=20261212):
    """95 % percentile bootstrap interval of the mean."""
    rng = random.Random(seed)
    means = sorted(statistics.fmean(rng.choices(values, k=len(values))) for _ in range(draws))
    return means[int(0.025 * draws)], means[int(0.975 * draws) - 1]


MARKS = (300, 600, 900, 1200, 1500)


def over_time(curve, marks=MARKS, slack=60):
    """Mean pass rate over an attempt: at every mark the last snapshot taken by then (0 before the first), and the hand-in."""
    broken = [c['label'] for c in curve if c.get('pass_rate') is None]
    if broken:
        raise ValueError('no grade for %s' % ', '.join(broken))
    snaps = sorted((c['at_seconds'], c['pass_rate']) for c in curve if c['label'] != 'hand-in')
    final = next(c['pass_rate'] for c in curve if c['label'] == 'hand-in')
    return statistics.fmean([next((p for t, p in reversed(snaps) if t <= mark + slack), 0.0) for mark in marks] + [final])


def compare(blocks, arm, base):
    """Differences arm - base over the blocks that have both."""
    rows = [(b['task'], b[arm] - b[base]) for b in blocks if b.get(arm) is not None and b.get(base) is not None]
    values = [d for _, d in rows]
    if not values:
        return {'arm': arm, 'base': base, 'blocks': 0}
    low, high = interval(values)
    return {'arm': arm, 'base': base, 'blocks': len(values), 'mean': statistics.fmean(values),
            'sd': statistics.stdev(values) if len(values) > 1 else None, 'low': low, 'high': high,
            'ahead': sum(v > 0 for v in values), 'behind': sum(v < 0 for v in values), 'p': sign_flip(values),
            'per_task': {t: round(d, 4) for t, d in rows}}


def line(row, outcome=''):
    if not row['blocks']:
        return '| %s%s - %s | 0 | | | | | |' % (outcome, row['arm'], row['base'])
    return '| %s%s - %s | %d | %+.1f | %+.1f to %+.1f | %s | %d / %d | %.4f%s |' % (
        outcome, row['arm'], row['base'], row['blocks'], 100 * row['mean'], 100 * row['low'], 100 * row['high'],
        '-' if row['sd'] is None else '%.1f' % (100 * row['sd']), row['ahead'], row['behind'], row['p'],
        '' if row.get('holm') is None else ' (Holm %.4f)' % row['holm'])


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('out', type=Path)
    parser.add_argument('--primary', nargs='+', default=['plan:flat', 'rules:flat'])
    parser.add_argument('--curves', type=Path)
    parser.add_argument('--regraded', action='store_true')
    parser.add_argument('--tasks', type=Path)
    parser.add_argument('--parts', type=Path)
    parser.add_argument('--allow-partial', action='store_true')
    args = parser.parse_args(argv[1:])
    plan = json.loads((args.out / 'plan.json').read_text(encoding='utf-8'))
    blocks = json.loads((args.out / 'blocks.json').read_text(encoding='utf-8'))
    complete = len(blocks) == plan['blocks']
    if not complete and not args.allow_partial:
        raise SystemExit('%d of %d blocks: the plan is not complete' % (len(blocks), plan['blocks']))
    results = {}
    for b in blocks:
        for arm in plan['arms']:
            path = args.out / ('%02d-%s-%s' % (b['number'], b['task'], arm)) / 'result.json'
            results[b['task'], arm] = json.loads(path.read_text(encoding='utf-8'))
        screen = plan.get('screen')
        if screen:
            path = args.out / ('%02d-%s-%s' % (b['number'], b['task'], screen['arm'])) / 'result.json'
            rewards = json.loads(path.read_text(encoding='utf-8')).get('rewards') or {}
            b[screen['arm']] = next((rewards[k] for k in ('pass_rate', 'f2p_pass_rate', 'reward') if rewards.get(k) is not None), None)
    built = {key: (r.get('rewards') or {}).get('compiled') != 0.0 for key, r in results.items()}
    timed, primary_time, in_the_run = [], [], None
    if args.curves:
        curves = {(b['task'], arm): json.loads((args.curves / ('%02d-%s-%s' % (b['number'], b['task'], arm)) / 'curve.json')
                                               .read_text(encoding='utf-8')) for b in blocks for arm in plan['arms']}
        timed = [{'task': b['task'], **{arm: over_time(curves[b['task'], arm]) for arm in plan['arms']}} for b in blocks]
        primary_time = [compare(timed, *pair.split(':')) for pair in args.primary]
        if args.regraded:
            in_the_run = {a: statistics.fmean(b[a] for b in blocks if b.get(a) is not None) for a in plan['arms']}
            for b in blocks:
                for arm in plan['arms']:
                    final = next(c for c in curves[b['task'], arm] if c['label'] == 'hand-in')
                    if 'graded_in_the_run' not in final:
                        raise SystemExit('%s %s: the hand-in was not graded again' % (b['task'], arm))
                    b[arm], built[b['task'], arm] = final['pass_rate'], final.get('compiled') != 0.0
    primary = [compare(blocks, *pair.split(':')) for pair in args.primary]
    for row, p in zip(primary + primary_time, holm([r.get('p', 1.0) for r in primary + primary_time])):
        row['holm'] = p
    names = list(plan['arms']) + ([plan['screen']['arm']] if plan.get('screen') else [])
    others = [compare(blocks, a, b) for a, b in itertools.combinations(names, 2)
              if '%s:%s' % (a, b) not in args.primary and '%s:%s' % (b, a) not in args.primary]
    only_built = [compare([b for b in blocks if built[b['task'], r['arm']] and built[b['task'], r['base']]], r['arm'], r['base'])
                  for r in primary]
    work = {}
    if args.tasks:
        import program_report
        for b in blocks:
            for arm in plan['arms']:
                row, _ = program_report.read_run(args.out / ('%02d-%s-%s' % (b['number'], b['task'], arm)), args.tasks, args.parts, [])
                work[b['task'] + ' ' + arm] = {'cross_writes': sum(row['cross_writes'].values()),
                                               'commands': sum(m['commands'] for m in row['work'].values()),
                                               'list_price': row['list_price'], 'files': row['files_written']}
    report = {'blocks': len(blocks), 'planned': plan['blocks'], 'primary': primary, 'only_compiled': only_built,
              'others': others, 'not_compiled': [' '.join(k) for k, ok in built.items() if not ok],
              'means': {a: statistics.fmean(b[a] for b in blocks if b.get(a) is not None) for a in names}, 'work': work}
    if in_the_run:
        report['means_graded_in_the_run'] = in_the_run
    if timed:
        report.update(primary_over_time=primary_time, over_time=timed,
                      means_over_time={a: statistics.fmean(b[a] for b in timed) for a in plan['arms']})
    (args.out / 'analysis.json').write_text(json.dumps(report, indent=1) + '\n', encoding='utf-8')
    if not complete:
        print('**Partial: %d of %d blocks. The primary tests count only when the plan is complete.**\n' % (len(blocks), plan['blocks']))
    print('Mean score: ' + ', '.join('%s %.1f %%' % (a, 100 * m) for a, m in report['means'].items()) + '\n')
    if in_the_run:
        print('The same, graded during the run: ' + ', '.join('%s %.1f %%' % (a, 100 * m) for a, m in in_the_run.items()) + '\n')
    if timed:
        print('Mean over the attempt: ' + ', '.join('%s %.1f %%' % (a, 100 * m) for a, m in report['means_over_time'].items()) + '\n')
    print('| difference | blocks | mean, points | 95 % interval | SD | ahead / behind | sign-flip p |')
    print('|---|---|---|---|---|---|---|')
    for row in primary:
        print(line(row))
    for row in primary_time:
        print(line(row, 'over time: '))
    for row in others:
        print(line(row))
    print('\nOnly blocks where both compiled:')
    for row in only_built:
        print(line(row))
    print('\nHand-ins that did not compile: %s' % (', '.join(report['not_compiled']) or 'none'))
    if work:
        print('\n| arm | writes over another\'s file, median | commands, median | list price, sum |')
        print('|---|---|---|---|')
        for arm in plan['arms']:
            mine = [w for k, w in work.items() if k.endswith(' ' + arm)]
            print('| %s | %g | %g | $%.0f |' % (arm, statistics.median(w['cross_writes'] for w in mine),
                                               statistics.median(w['commands'] for w in mine), sum(w['list_price'] for w in mine)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
