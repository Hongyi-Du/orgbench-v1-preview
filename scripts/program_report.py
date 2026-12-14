"""What each ProgramBench attempt reached and how its members worked (evaluator side: names the hidden tests' parts).

For every run folder with one finished attempt, and only from its own records:
  - the share of hidden tests that pass, also per part of the part list (the tests that part_check read);
  - the curve over time, when grade_program_snapshots.py has graded the snapshots (--curves);
  - per member: commands, writes to the work folder, the minute of the last one, launches, how often the same command
    ended the work again and again, and the minutes with at least one command;
  - files that several members wrote, and writes to a file that another member wrote last, per ten minutes;
  - tokens and the list price, added up from the steps of the members' streams (agy's results give the conversation's
    running total, which the wrapper before 5ddbc65 added up over the launches of a member).
For every two runs of the same task it adds how many tests only one of them passes.

Usage: python -I -S -B -X utf8 scripts/program_report.py OUT.json RUN_DIR [RUN_DIR ...] --tasks TASKS_DIR
       [--parts PARTS_DIR] [--curves CURVES_DIR [CURVES_DIR ...]]
Prints a table in Markdown. Do not show the output to a member.
"""
import argparse
import collections
import itertools
import json
import posixpath
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from orgbench_preview.members import LIST_PRICES  # noqa: E402  (stdlib-only module)

WRITTEN = re.compile(r'&& cat > (\'[^\']+\'|"[^"]+"|\S+) && echo "wrote \d+ bytes')          # the write_file tool
# a redirection's target has a dot or a slash in its name (or is a Makefile): `-> i32`, `=> x` and `<b>HI</b>` inside the
# text are none
SHELL_WRITE = re.compile(r'(?:\bcat|\becho|\bprintf|<<\s*[\'"]?\w+[\'"]?)[^\n|;&]*?(?<![-=>])>{1,2}\s*'
                         r'((?=[\w$~-]*[./])[\w./$~-]+|Makefile\b)|'
                         r'\bsed\s+-i\S*\s[^\n;&|]*?\s([\w./-]+\.\w+)\s*(?:$|[\n;&|])|'
                         r'\btee\s+(?:-a\s+)?([\w./-]+)', re.M)
# the text of a heredoc is a file's content, not commands; what stands behind its opening word on the line is kept
HEREDOC = re.compile(r'<<-?[ \t]*(["\']?)(\w+)\1([^\n]*)\n.*?\n[ \t]*\2[ \t]*(?=\n|$|\))', re.S)
CD = re.compile(r'(?:^|[;&|({\n])\s*(?:cd|pushd)\s+("[^"]*"|\'[^\']*\'|[^\s;&|)]+)')
# an edit by a small Python program, the way these members change most files once they exist: open(p, "w"), p.write_text
PYTHON = re.compile(r'\bpython3?\s+(?:-\S+\s+)*(?:-c\b|-\s|<<|/dev/stdin)')
PYTHON_WRITE = re.compile(r'\bopen\(\s*([^,()]+?)\s*,\s*(?:mode\s*=\s*)?\\?["\'][wa]b?\+?\\?["\']|([\w.]+|Path\([^()]*\))\.write_(?:text|bytes)\(')
LITERAL = re.compile(r'["\']([^"\'\n\\]+)\\?["\']')
OUTSIDE = re.compile(r'^(/tmp|/dev|/orgbench|/opt|/logs|/proc|~|\$|\.agy-home)')      # .agy-home: notes agy asks a member for


def rows_of(path):
    return [json.loads(x) for x in path.read_text(encoding='utf-8', errors='replace').splitlines() if x.strip()]


def folder_at(command, position, root):
    """The folder a shell command stands in at a position: the work folder, or where its last `cd` before that went.
    '' when that cannot be told (a variable, `cd -`)."""
    folder = root
    for found in CD.finditer(command, 0, position):
        target = found.group(1).strip('\'"')
        if target.startswith('/'):
            folder = target
        elif not target or target[0] in '-$~`':
            folder = ''
        elif folder:
            folder = posixpath.normpath(posixpath.join(folder, target))
    return folder


def python_targets(command):
    """Names of the files that Python programs in a shell command write: a literal, or what the variable was given."""
    out = []
    for m in PYTHON_WRITE.finditer(command) if PYTHON.search(command) else []:
        target = (m.group(1) or m.group(2)).strip()
        literal = LITERAL.search(target)
        if literal:
            out.append(literal.group(1))
            continue
        for given in re.finditer(r'(?:^|[\n;\'" ])%s\s*=\s*(?:Path\()?([^\n;]+)|\bfor\s+%s(?:\s*,\s*\w+)*\s+in\s*[\[(](.+?)[\])]\s*:'
                                 % ((re.escape(target),) * 2), command, re.S):
            values = LITERAL.findall(given.group(1) or given.group(2))
            out += values[:1] if given.group(1) else values
    return [n for n in dict.fromkeys(out) if re.fullmatch(r'[\w./~-]*\w', n)]


def written_files(row, root='/workspace'):
    """Files of the work folder that one recorded command writes, relative to it. A relative name counts where the command
    stands at that point: members try things out in `cd /tmp/x && cat > src/a.md`."""
    command = row.get('command') or ''
    if row.get('tool') == 'write_file':
        found = [m.group(1).strip('\'"') for m in WRITTEN.finditer(command)]
    else:
        command, found = HEREDOC.sub(lambda m: '<<' + m.group(2) + m.group(3), command), []
        for m in SHELL_WRITE.finditer(command):
            name, folder = next(g for g in m.groups() if g), folder_at(command, m.start(), root)
            if name[0] in '/~$':
                found.append(name)
            elif folder:
                found.append(posixpath.normpath(posixpath.join(folder, name)))
        program = PYTHON.search(row.get('command') or '')
        folder = folder_at(row['command'], program.start(), root) if program else ''
        found += [n if n[0] in '/~' else posixpath.normpath(posixpath.join(folder, n))
                  for n in python_targets(row.get('command') or '') if n[0] in '/~' or folder]
    out = []
    for name in found:
        if name.startswith(root + '/'):
            name = name[len(root) + 1:]
        if name and not name.startswith('/') and not OUTSIDE.match(name) and name not in out:
            out.append(name.removeprefix('./'))
    return out


def member_work(commands):
    """member -> how it worked, from the attempt's command log."""
    start = min(r['at'] for r in commands)
    out = {}
    for member in sorted({r['member'] for r in commands}):
        mine = [r for r in commands if r['member'] == member]
        writes = [(r['at'], f) for r in mine if r.get('return_code') == 0 for f in written_files(r)]
        same = 1
        while same < len(mine) and mine[-same - 1]['command'] == mine[-1]['command']:
            same += 1
        out[member] = {'commands': len(mine), 'writes': len(writes), 'files': sorted({f for _, f in writes}),
                       'last_write_minute': round((max(a for a, _ in writes) - start) / 60, 1) if writes else None,
                       'busy_minutes': len({int((r['at'] - start) // 60) for r in mine}), 'same_last_command': same,
                       'commands_per_10_minutes': dict(sorted(collections.Counter(
                           str(int((r['at'] - start) // 600) * 10) for r in mine).items(), key=lambda x: int(x[0])))}
    return out


def cross_writes(commands):
    """Writes to a file whose last writer was another member: ten-minute start -> count."""
    last, out = {}, collections.Counter()
    start = min(r['at'] for r in commands)
    for row in sorted(commands, key=lambda r: r['at']):
        if row.get('return_code') != 0:
            continue
        for name in written_files(row):
            if last.setdefault(name, row['member']) != row['member']:
                out[str(int((row['at'] - start) // 600) * 10)] += 1
            last[name] = row['member']
    return dict(sorted(out.items(), key=lambda x: int(x[0])))


def usage_of(members_dir):
    """(tokens, list price, launches) over the members' streams, added up step by step."""
    tokens, price, launches, seen = collections.Counter(), 0.0, {}, set()
    for stream in sorted(members_dir.glob('*/stream.jsonl')):
        for line in stream.read_text(encoding='utf-8', errors='replace').splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            launches[stream.parent.name] = launches.get(stream.parent.name, 0) + (event.get('subtype') == 'init')
            message = event.get('message') or {}
            used = message.get('usage') if event.get('type') == 'assistant' else None
            if not used or (message.get('id') and message['id'] in seen):
                continue
            seen.add(message.get('id'))
            step = [used.get(k) or 0 for k in ('input_tokens', 'output_tokens', 'cache_read_input_tokens',
                                               'cache_creation_input_tokens')]
            tokens.update(dict(zip(('input', 'output', 'cached', 'cache_written'), step)))
            rates = LIST_PRICES.get(message.get('model'))
            if rates:
                price += sum(a * b for a, b in zip(step, rates)) / 1e6
    return dict(tokens), round(price, 2), launches


def statuses(results, listed):
    """(group, test) -> passed, for the tests that count."""
    out = {}
    for group, info in listed['groups'].items():
        ignored = set(info.get('ignored') or [])
        for name in dict.fromkeys(info['tests']):
            if name not in ignored:
                out[group, name] = (results.get(group) or {}).get(name) == 'passed'
    return out


def part_shares(status, main, parts):
    """part number -> [passed, tests] over the tests whose part was read; 0 holds those of no part."""
    out = {number: [0, 0] for number in range(parts + 1)}
    for (_, name), passed in status.items():
        if name in main and main[name] in out:
            out[main[name]][0] += passed
            out[main[name]][1] += 1
    return {n: x for n, x in out.items() if x[1]}


def read_run(run_dir, tasks, parts_dir, curves):
    attempts = rows_of(run_dir / 'attempts.jsonl')
    if len(attempts) != 1:
        raise ValueError('%s has %d attempts' % (run_dir, len(attempts)))
    attempt, trial = attempts[0], Path(attempts[0]['trial_dir'])
    task = attempt['task']
    listed = json.loads((tasks / task / 'tests' / 'tests.json').read_text(encoding='utf-8'))
    results = trial / 'verifier' / 'results.json'
    status = statuses(json.loads(results.read_text(encoding='utf-8')) if results.exists() else {}, listed)
    tokens, price, launches = usage_of(trial / 'agent' / 'members')
    commands = rows_of(trial / 'agent' / 'commands.jsonl')
    work = member_work(commands)
    writers = collections.Counter(f for m in work.values() for f in m['files'])
    row = {'run': run_dir.name, 'task': task, 'members': len(work), 'rewards': attempt.get('rewards'),
           'exception': attempt.get('exception'), 'seconds': attempt.get('seconds'), 'tokens': tokens, 'list_price': price,
           'launches': launches, 'work': work, 'files_written': len(writers),
           'files_of_several_members': sum(n > 1 for n in writers.values()), 'cross_writes': cross_writes(commands),
           'curve': None, 'parts': None}
    for folder in curves:
        if (folder / run_dir.name / 'curve.json').exists():
            row['curve'] = [(c['at_seconds'], c.get('pass_rate')) for c in json.loads(
                (folder / run_dir.name / 'curve.json').read_text(encoding='utf-8'))]
    if parts_dir and (parts_dir / task / 'check-1' / 'answer.json').exists():
        titles = [p['title'] for p in json.loads((parts_dir / task / 'parts.json').read_text(encoding='utf-8'))['parts']]
        main = {t: v['main'] for t, v in json.loads(
            (parts_dir / task / 'check-1' / 'answer.json').read_text(encoding='utf-8'))['tests'].items()}
        row['parts'] = {str(n): {'title': titles[n - 1] if n else '(no part)', 'passed': x[0], 'tests': x[1]}
                        for n, x in part_shares(status, main, len(titles)).items()}
    return row, status


def pairs(rows, status):
    """For every two runs of one task: tests only the first passes, only the second, both, neither."""
    out = []
    for a, b in itertools.combinations(rows, 2):
        if a['task'] == b['task']:
            x, y = status[a['run']], status[b['run']]
            out.append({'task': a['task'], 'first': a['run'], 'second': b['run'],
                        'only_first': sum(x[t] and not y[t] for t in x), 'only_second': sum(y[t] and not x[t] for t in x),
                        'both': sum(x[t] and y[t] for t in x), 'neither': sum(not x[t] and not y[t] for t in x)})
    return out


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('out', type=Path)
    parser.add_argument('runs', nargs='+', type=Path)
    parser.add_argument('--tasks', type=Path, required=True)
    parser.add_argument('--parts', type=Path)
    parser.add_argument('--curves', nargs='*', type=Path, default=[])
    args = parser.parse_args(argv[1:])
    rows, status = [], {}
    for run_dir in args.runs:
        row, status[run_dir.name] = read_run(run_dir, args.tasks, args.parts, args.curves)
        rows.append(row)
    args.out.write_text(json.dumps({'runs': rows, 'pairs': pairs(rows, status)}, indent=1) + '\n', encoding='utf-8')
    print('| run | pass rate | curve | last write, min | commands | files (shared) | writes over another\'s, first 10 min / all | '
          'list price |')
    print('|---|---|---|---|---|---|---|---|')
    for r in rows:
        rate = (r['rewards'] or {}).get('pass_rate')
        last = [m['last_write_minute'] for m in r['work'].values() if m['last_write_minute'] is not None]
        print('| %s | %s | %s | %s | %d | %d (%d) | %d / %d | $%.2f |' % (
            r['run'], '-' if rate is None else '%.1f%%' % (100 * rate),
            ' '.join('-' if c[1] is None else '%.0f' % (100 * c[1]) for c in r['curve'] or []) or '-',
            '-' if not last else '%.0f' % max(last), sum(m['commands'] for m in r['work'].values()), r['files_written'],
            r['files_of_several_members'], r['cross_writes'].get('0', 0), sum(r['cross_writes'].values()), r['list_price']))
    for p in pairs(rows, status):
        print('%s: only %s %d, only %s %d, both %d, neither %d' % (
            p['task'], p['first'], p['only_first'], p['second'], p['only_second'], p['both'], p['neither']))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
