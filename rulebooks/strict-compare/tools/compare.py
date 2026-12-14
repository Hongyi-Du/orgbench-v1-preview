r"""Run the same cases with the reference program and with ours and show every difference.

    python3 /orgbench/tools/compare.py CASES [CASES ...] [--ours PATH] [--only TEXT] [--lines 12] [--timeout 20]
    python3 /orgbench/tools/compare.py --coverage CASES [CASES ...]

CASES is a text file. A line that starts with ### begins a case and names it; the lines below it are a shell script in
which $P is the program:

    ### two files, one of them missing
    printf 'a b\n' > one.txt
    $P one.txt two.txt

    ### text from a pipe
    printf 'a\nb\n' | $P --lines

Every case starts in an empty folder with an empty HOME. It runs twice with the reference program and once with ours, at
the same path and under the same name. Compared, byte for byte: everything the case prints (standard output and standard
error), its exit code, and every file it leaves behind. What differs between the two runs of the reference, such as a
time or a process number, is compared with its digits masked. Do not redirect output to /dev/null in a case: what a case
hides, nobody compares.

--coverage runs nothing of ours: it collects the commands and options that the reference's help names and lists those
that no case uses yet.
The reference is /opt/reference/executable (--reference PATH), ours is ./executable. Exit code 1 when a case differs.
"""
import argparse
import difflib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

LIMIT = 2_000_000                   # bytes of a stream or a file that are compared line by line
OPTION = re.compile(r'(?<![\w/=-])(--?[A-Za-z][\w-]*)')


def read_cases(paths):
    """[(name, script)] in the order of the files; text before the first ### is a comment."""
    cases = []
    for path in paths:
        name, lines = None, []
        for line in Path(path).read_text(encoding='utf-8', errors='replace').splitlines() + ['### ']:
            if line.startswith('###'):
                if name is not None and any(x.strip() for x in lines):
                    cases.append((name, '\n'.join(lines).strip('\n') + '\n'))
                name, lines = line[3:].strip() or '(no name)', []
            else:
                lines.append(line)
    return cases


def files_of(folder):
    """path -> content of every file (a link: its target) and folder below FOLDER."""
    out = {}
    for path in sorted(Path(folder).rglob('*')):
        name = path.relative_to(folder).as_posix()
        if path.is_symlink():
            out[name] = b'link to ' + os.readlink(path).encode()
        elif path.is_dir():
            out[name + '/'] = b''
        elif path.is_file():
            try:
                out[name] = path.read_bytes()
            except OSError as error:
                out[name] = ('unreadable: %s' % error.strerror).encode()
    return out


def run(program, script, place, timeout):
    """One run of a case below PLACE, which is emptied first: {'exit', 'stdout', 'stderr', 'files'}."""
    shutil.rmtree(place, ignore_errors=True)
    work, home, programs = place / 'work', place / 'home', place / 'bin'
    for folder in (work, home, programs):
        folder.mkdir(parents=True)
    link = programs / 'executable'
    link.symlink_to(program)
    env = dict(os.environ, P=str(link), HOME=str(home))
    shell = shutil.which('bash') or 'sh'
    process = subprocess.Popen([shell, '-c', script], cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, start_new_session=True)
    try:
        out, err = process.communicate(timeout=timeout)
        code = process.returncode
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, 9)
        except OSError:
            process.kill()
        out, err = process.communicate()
        code = 'still running after %g s' % timeout
    return {'exit': code, 'stdout': out, 'stderr': err, 'files': files_of(work)}


def lines_of(data, masked):
    text = data[:LIMIT].decode('utf-8', 'replace')
    return (re.sub(r'\d+', '#', text) if masked else text).splitlines(keepends=True)


def stream_difference(first, second, ours, limit):
    """Lines that tell how OURS differs from the reference's two runs; [] when it does not."""
    if ours in (first, second):
        return []
    if b'\0' in first[:LIMIT] or b'\0' in ours[:LIMIT]:
        return ['binary content differs (reference %d bytes, ours %d)' % (len(first), len(ours))]
    masked = first != second
    if masked and lines_of(first, True) != lines_of(second, True):
        return ['(the reference itself gives something else every time: compare by eye)']
    a, b = lines_of(first, masked), lines_of(ours, masked)
    if a == b:
        return [] if masked else ['(differs in bytes that are no text, or after the first %d bytes)' % LIMIT]
    diff = [x.rstrip('\n') for x in difflib.unified_diff(a, b, 'reference', 'ours', n=1)][2:]
    return diff[:limit] + (['... %d more lines' % (len(diff) - limit)] if len(diff) > limit else [])


def differences(first, second, ours, limit):
    """Everything in which a run of ours differs from two runs of the reference, as lines to print."""
    out = []
    if ours['exit'] != first['exit']:
        out.append('exit code: reference %s, ours %s' % (first['exit'], ours['exit']))
    for stream in ('stdout', 'stderr'):
        lines = stream_difference(first[stream], second[stream], ours[stream], limit)
        if lines:
            out += [stream + ':'] + ['  ' + x for x in lines]
    steady = [f for f in first['files'] if f in second['files']]
    moving = set(first['files']) ^ set(second['files'])
    missing = [f for f in steady if f not in ours['files']]
    extra = [f for f in ours['files'] if f not in first['files'] and f not in second['files'] and not moving]
    for text, names in (('only the reference writes', missing), ('only ours writes', extra)):
        if names:
            out.append('%s: %s%s' % (text, ', '.join(names[:12]), ' and %d more' % (len(names) - 12) if len(names) > 12 else ''))
    changed = []
    for name in steady:
        if name in ours['files']:
            lines = stream_difference(first['files'][name], second['files'][name], ours['files'][name], limit)
            if lines:
                changed.append((name, lines))
    for name, lines in changed[:4]:
        out += ['file %s:' % name] + ['  ' + x for x in lines]
    if len(changed) > 4:
        out.append('%d more files differ: %s' % (len(changed) - 4, ', '.join(n for n, _ in changed[4:16])))
    return out


def commands_of(text):
    """The commands a help text lists: the first words of the indented lines below a heading that speaks of commands."""
    out, heading = [], False
    for line in text.splitlines():
        if line and not line[0].isspace():
            heading = bool(re.search(r'\b(sub)?commands?\b', line, re.I)) and not re.match(r'usage', line, re.I)
        found = re.match(r'\s{1,8}([a-z][\w-]*)(?:[,:\s]|$)', line) if heading else None
        if found and found.group(1) not in ('help', *out):
            out.append(found.group(1))
    return out[:60]


def help_texts(program, timeout):
    """command -> its help; '' is the program itself."""
    def ask(*words):
        for flag in ('--help', '-h'):
            try:
                done = subprocess.run([program, *words, flag], capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout)
            except (OSError, subprocess.TimeoutExpired):
                continue
            text = (done.stdout + done.stderr).decode('utf-8', 'replace')
            if text.strip():
                return text
        return ''
    texts = {'': ask()}
    texts.update((command, ask(command)) for command in commands_of(texts['']))
    return texts


def option_groups(text):
    """The options a help text names, spellings of one option together: [('-d', '--dest-dir'), ('--open',), ...]."""
    groups, seen = [], set()
    for line in text.splitlines():
        entry = re.match(r'\s*(-.*?)(?:\s{2,}|\t|$)', line)
        names = tuple(dict.fromkeys(OPTION.findall(entry.group(1)))) if entry else ()
        if names and not seen & set(names):
            groups.append(names)
            seen |= set(names)
    return groups + [(name,) for name in dict.fromkeys(OPTION.findall(text)) if name not in seen]


def uncovered(texts, cases):
    """command -> options of its help that no case uses together with that command; None: no case uses the command."""
    out = {}
    for command, text in texts.items():
        mine = '\n'.join(script for _, script in cases
                         if not command or re.search(r'(?<![\w-])%s(?![\w-])' % re.escape(command), script))
        if command and not mine:
            out[command] = None
            continue
        given = {'--help', '-h'} | ({'--version', '-V'} if command else set())
        left = ['/'.join(names) for names in option_groups(text) if not given & set(names)
                and not any(re.search(r'(?<![\w-])%s(?![\w-])' % re.escape(n), mine) for n in names)]
        if left:
            out[command] = left
    return out


def main(argv):
    parser = argparse.ArgumentParser(description='Run cases with the reference program and with ours; show every difference.',
                                     epilog='A case file: "### name", then shell lines in which $P is the program.')
    parser.add_argument('cases', nargs='+')
    parser.add_argument('--ours', default='./executable')
    parser.add_argument('--reference', default='/opt/reference/executable')
    parser.add_argument('--only', help='run only cases whose name contains this text')
    parser.add_argument('--lines', type=int, default=12, help='lines shown per difference')
    parser.add_argument('--timeout', type=float, default=20)
    parser.add_argument('--coverage', action='store_true', help='list commands and options that no case uses')
    args = parser.parse_args(argv)
    cases = [c for c in read_cases(args.cases) if not args.only or args.only.lower() in c[0].lower()]
    if not cases:
        print('no case found: a case starts with a line "### name"')
        return 2
    if not Path(args.reference).exists():
        print('there is no reference program at %s' % args.reference)
        return 2
    if args.coverage:
        left = uncovered(help_texts(args.reference, args.timeout), cases)
        for command, options in left.items():
            print('%s: %s' % (command or '(the program itself)', 'no case at all' if options is None else 'not used: ' + ' '.join(options)))
        print('%d cases; %s' % (len(cases), '%d commands with something left' % len(left) if left else 'every command and option of the help is used'))
        return 0
    ours = Path(args.ours).resolve()
    if not ours.is_file():
        print('there is no program at %s; build first' % ours)
        return 2
    place = Path(tempfile.mkdtemp(prefix='compare-'))
    different = []
    try:
        for name, script in cases:
            first, second = (run(args.reference, script, place / 'case', args.timeout) for _ in range(2))
            found = differences(first, second, run(ours, script, place / 'case', args.timeout), args.lines)
            if found:
                different.append(name)
                print('DIFFERENT  %s' % name)
                print('\n'.join('    ' + x for x in found), flush=True)
    finally:
        shutil.rmtree(place, ignore_errors=True)
    print('%d cases: %d the same, %d different%s' % (len(cases), len(cases) - len(different), len(different),
                                                    ''.join('\n  - ' + n for n in different)))
    return 1 if different else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
