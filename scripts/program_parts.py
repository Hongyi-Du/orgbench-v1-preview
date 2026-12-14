"""Part lists for ProgramBench tasks (rebuild a program from its executable and documentation): the counterpart of
scripts/part_list.py and scripts/part_check.py. The rules for the list are the same: it is added behind the unchanged
statement, gives no interface, no file and no order, and is written from public material only.

  material  what any solver can see, collected in the task's image as the solver's user and without network: the text
            files of /workspace and what `./executable` prints without arguments, for --help, -h and help, and for
            `<command> --help` of the commands that its help lists. Saved as <task>/work/program.md;
  list      a model sees only that file and returns 4 to 8 parts (a title, one sentence, one to three quotes); a program
            refuses a list that names something the material does not contain, quotes it wrongly, is too long, makes a
            part of tests or documentation, or gives an order; the problems go back to the model at most --repairs times;
  check     (evaluator side; its output must not reach a member) a model reads the names of the hidden tests and says
            for each which part it mainly tests and which other parts must work for it. Asked --reads times in separate
            sessions; for more than MAX_TESTS tests an even sample is read. The program computes
              largest_part      share of the tests that mainly test the largest part;
              parts_with_tests  parts that at least 5 % of the tests mainly test;
              cross_tests       share of the tests that need another part as well.

A second kind of task, rebuilding a whole software system (SWE-Marathon, scripts/port_swe_marathon.py), goes through the
same steps with other material, saved as <task>/work/task.md: the statement, the files of the work folder and what they
say about themselves, the folders of the reference, and the names of the visible tests.

Usage: python -I -S -B -X utf8 scripts/program_parts.py TASKS_DIR OUT_DIR --tasks NAME [NAME ...]
       [--model gemini-4-hydrogen-high] [--repairs 3] [--reads 2] [--workers 3]
Writes OUT_DIR/<task>/{work/program.md, parts.json, parts.md, check.json}. What is already there is kept.
"""
import argparse
import collections
import concurrent.futures
import json
import re
import sys
import tomllib
import uuid
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import admission_dynamic as admission  # noqa: E402  (docker)
import part_list  # noqa: E402

MAX_MATERIAL, MAX_FILE, MAX_TESTS = 400_000, 60_000, 300
COLLECT = r'''
cd /workspace
echo "=== FILES"; find . -path ./.git -prune -o -type f -printf '%P (%s bytes)\n' | sort | head -400
find . -path ./.git -prune -o -type f \( -iname '*.md' -o -iname '*.txt' -o -iname '*.rst' -o -iname '*.adoc' -o -iname '*.org' \
  -o -iname '*.[1-8]' -o -iname 'readme*' -o -iname '*.texi' -o -iname '*.pod' \) -size -300k -printf '%P\n' | sort |
  grep -viE '(^|/)(license|copying|changelog|changes|news|authors|contributing|code_of_conduct|security)' | head -120 |
  while IFS= read -r f; do grep -qI . "$f" || continue; echo "=== DOCUMENT $f"; head -c %d "$f"; echo; done
show() { echo "=== OUTPUT OF: ./executable $*"; timeout 10 ./executable "$@" </dev/null 2>&1 | head -c 20000; echo; }
export PAGER=cat MANPAGER=cat TERM=dumb NO_COLOR=1
show; show --help; show -h; show help
{ timeout 10 ./executable --help </dev/null; timeout 10 ./executable help </dev/null; timeout 10 ./executable </dev/null; } 2>&1 |
  sed 's/\x1b\[[0-9;]*m//g' | grep -oE '^ {1,8}[a-z][a-z0-9_-]+( {2,}|$|, )' | tr -d ' ,' | awk '!s[$0]++' | head -70 |
  while IFS= read -r c; do echo "=== OUTPUT OF: ./executable $c --help"; timeout 10 ./executable "$c" --help </dev/null 2>&1 | head -c 5000; echo; done
'''
PROMPT = """You divide the work of rebuilding one command-line program among a team of software engineers who will write it
together, all at the same time, as one new code base. `program.md` in your folder holds everything the team is given
about the program besides the executable itself: its documentation and what it prints for help. Read all of it. Use
nothing else: not what you may remember about how the original program is built.

Return one JSON object and nothing after it:

{"parts": [{"title": "...", "does": "...", "quotes": ["..."]}, ...]}

Rules:
- %d to %d parts. Together they cover everything the program does: its commands and options, what it reads, what it
  prints, its errors and exit codes. Do not make a part of writing tests, of documentation or of building the program.
- Each part is one responsibility that one engineer can own. Make the parts as equal in work as you can judge: split what
  is large, join what is small. A part says which piece of the program it is, not how to build it.
- "title": at most 8 words. "does": one plain sentence of at most 25 words that says what the part is responsible for.
- Use only names that stand in program.md. Do not name files, modules, classes or functions of the new program, and do
  not propose interfaces between parts.
- Give no order: do not say that a part comes first, or that it needs another part.
- "quotes": one to three passages of program.md, at least four words each, copied word for word, that describe what the
  part delivers.
"""
CHECK = """You check how the hidden tests of one program fall on the parts of a list. In your folder:

- `parts.json`: the numbered parts;
- `program.md`: what is known about the program;
- `tests.json`: the names of tests that run the program and check its behaviour.

Read all three. Return one JSON object and nothing after it:

{"tests": {"<test name>": {"main": <part number>, "also": [<other part numbers>]}, ...}}

- "main": the part whose behaviour the test is about; 0 when no part of the list covers it.
- "also": every other part that must work for this test to pass (for example reading the input or parsing the options,
  when that is a part of its own). Leave it empty when the test needs nothing else.
Give every test of tests.json, with its name copied exactly.
"""
HEADER = """

---

# Parts

The program is one deliverable and is graded as a whole. For dividing the work it can be seen as the following %d parts.
The list adds no requirement and fixes no interface, file or order; what the executable does and the list does not
mention still counts.

"""
SYSTEM_COLLECT = r'''
cd "$1"
echo "=== FILES OF THE WORK FOLDER"; git ls-files | head -500
echo "=== WHAT THE SOURCE FILES SAY ABOUT THEMSELVES"
git ls-files '*.rs' | while IFS= read -r f; do
  d=$(grep -m 6 -E '^//! *[A-Za-z]' "$f"); [ -n "$d" ] && printf '%s\n%s\n' "--- $f" "$d"; done | head -c 60000
for r in /reference /opt/k8s-reference /opt/reference; do
  [ -d "$r" ] || continue
  n=$(find "$r" -type f -not -path '*/node_modules/*' | head -401 | wc -l)
  if [ "$n" -le 400 ]; then echo "=== FILES OF THE REFERENCE $r"; find "$r" -type f -printf '%p (%s bytes)\n' | sort
  else echo "=== FOLDERS OF THE REFERENCE $r"; find "$r" -maxdepth 5 -type d -not -path '*/node_modules/*' | sort | head -700; fi
done
echo "=== NAMES OF THE VISIBLE TESTS"
[ -f filter.json ] && head -c 60000 filter.json
git ls-files | grep -E '(^|/)tests/.*\.rs$' | while IFS= read -r f; do
  t=$(grep -oE '^ *(pub )?(async )?fn [a-z0-9_]+' "$f" | awk '{print $NF}' | head -40 | tr '\n' ' '); [ -n "$t" ] && printf '%s\n%s\n' "--- $f" "$t"
done | head -c 120000
'''
SYSTEM_PROMPT = """You divide the work of rebuilding one software system among a team of software engineers who will write it together,
all at the same time, in one code base. `task.md` in your folder holds what the team is given: the statement of the
task, the files of the work folder and what they say about themselves, the folders of the reference, and the names of
the visible tests. Read all of it. Use nothing else: not what you may remember about how the system was really rebuilt.

Return one JSON object and nothing after it:

{"parts": [{"title": "...", "does": "...", "quotes": ["..."]}, ...]}

Rules:
- %d to %d parts. Together they cover everything the statement asks for. Do not make a part of writing tests, of
  documentation or of building the project.
- Each part is one responsibility that one engineer can own. Make the parts as equal in work as you can judge; how much
  of the reference and how many of the visible tests belong to it help. Split what is large, join what is small. A part
  says which piece of the system it is, not how to build it.
- "title": at most 8 words. "does": one plain sentence of at most 25 words that says what the part is responsible for.
- Use only names that stand in task.md. Do not name files, and do not propose interfaces between parts.
- Give no order: do not say that a part comes first, or that it needs another part.
- "quotes": one to three passages of task.md, at least four words each, copied word for word, that describe what the
  part delivers.
"""
SYSTEM_CHECK = """You check how the tests that grade one software system fall on the parts of a list. In your folder:

- `parts.json`: the numbered parts;
- `task.md`: what is known about the system;
- `tests.json`: the names of tests that check it.

Read all three. Return one JSON object and nothing after it:

{"tests": {"<test name>": {"main": <part number>, "also": [<other part numbers>]}, ...}}

- "main": the part whose behaviour the test is about; 0 when no part of the list covers it.
- "also": every other part that must work for this test to pass (for example a storage layer or shared types, when that is
  a part of its own). Leave it empty when the test needs nothing else.
Give every test of tests.json, with its name copied exactly.
"""
SYSTEM_HEADER = """

---

# Parts

The system is one deliverable and is graded as a whole. For dividing the work it can be seen as the following %d parts.
The list adds no requirement and fixes no interface, file or order; what the statement asks for and the list does not
mention still counts.

"""
TESTISH = re.compile(r'\b(?:writ\w+ (?:unit |integration )?tests?|test suite|documentation|build (?:system|script)|compile\.sh)\b', re.I)


def render(parts, header=HEADER):
    return header % len(parts) + part_list.render(parts).split('\n\n', 5)[-1]


def system_material(task_dir):
    """The public material of a task that rebuilds a system, as one text, or a RuntimeError."""
    env = tomllib.loads((task_dir / 'task.toml').read_text(encoding='utf-8'))['environment']
    code, out, err = admission.docker(['run', '--rm', '--network', 'none', '--entrypoint', 'bash', env['docker_image'], '-c',
                                       SYSTEM_COLLECT, 'collect', env['workdir']], 900)
    if code != 0 or '=== NAMES OF THE VISIBLE TESTS' not in out:
        raise RuntimeError('no material (exit %s): %s' % (code, err.strip()[-300:]))
    return ('=== STATEMENT\n%s\n%s' % ((task_dir / 'instruction.md').read_text(encoding='utf-8'), out))[:MAX_MATERIAL]


def material(task_dir):
    """The public material of a task as one text, or a RuntimeError."""
    task = tomllib.loads((task_dir / 'task.toml').read_text(encoding='utf-8'))
    code, out, err = admission.docker(['run', '--rm', '--network', 'none', '--user', task['agent']['user'], '--entrypoint',
                                       'bash', task['environment']['docker_image'], '-c', COLLECT.replace('%d', str(MAX_FILE))], 900)
    if code != 0 or '=== OUTPUT OF: ./executable' not in out:
        raise RuntimeError('no material (exit %s): %s' % (code, err.strip()[-300:]))
    out = re.sub(r'\x1b\[[0-9;?]*[A-Za-z]', '', out)
    if len(out) > MAX_MATERIAL:             # keep the file list and the help, cut the documents
        head, mark, help_text = out.partition('=== OUTPUT OF: ./executable')
        out = head[:max(0, MAX_MATERIAL - len(help_text))] + '\n(documents cut here)\n' + (mark + help_text)[:MAX_MATERIAL]
    return out


def check_parts(answer, text, file='program.md'):
    """The problems of a list against the material in `file`; an empty list accepts it."""
    parts = answer.get('parts') if isinstance(answer, dict) else None
    if not isinstance(parts, list) or not all(isinstance(p, dict) for p in parts):
        return ['"parts" is not a list of objects']
    problems = []
    if not part_list.MIN_PARTS <= len(parts) <= part_list.MAX_PARTS:
        problems.append('%d parts; %d to %d are allowed' % (len(parts), part_list.MIN_PARTS, part_list.MAX_PARTS))
    lower = part_list.plain(text).lower()
    for number, part in enumerate(parts, 1):
        bad = [k for k, kind in (('title', str), ('does', str), ('quotes', list)) if not isinstance(part.get(k), kind) or not part[k]]
        if bad:
            problems.append('part %d: %s missing or empty' % (number, ', '.join('"%s"' % k for k in bad)))
            continue
        said = part['title'] + ' ' + part['does']
        if len(part['title'].split()) > 12:
            problems.append('part %d: the title has more than 8 words' % number)
        if len(part['does'].split()) > part_list.MAX_WORDS:
            problems.append('part %d: "does" has %d words; at most 25' % (number, len(part['does'].split())))
        for quote in part['quotes']:
            if len(part_list.plain(str(quote)).split()) < 4:
                problems.append('part %d: the quote "%s" has fewer than four words' % (number, quote))
            elif part_list.plain(str(quote)).lower() not in lower:
                problems.append('part %d: %s does not contain the quote "%s"' % (number, file, quote))
        for name in part_list.code_names(said):
            if part_list.plain(name).rstrip('()').lower() not in lower:
                problems.append('part %d: the name "%s" does not stand in %s' % (number, name, file))
        if any(part_list.ORDER.search(part[k]) for k in ('title', 'does')):
            problems.append('part %d: the text refers to other parts or gives an order' % number)
        if TESTISH.search(said):
            problems.append('part %d: tests, documentation and building the program are not parts' % number)
    titles = [p.get('title') for p in parts]
    if len(set(map(str, titles))) != len(titles):
        problems.append('two parts have the same title')
    return problems


Kind = collections.namedtuple('Kind', 'file material prompt check header')
PROGRAM = Kind('program.md', material, PROMPT, CHECK, HEADER)
SYSTEM = Kind('task.md', system_material, SYSTEM_PROMPT, SYSTEM_CHECK, SYSTEM_HEADER)


def kind_of(task_dir):
    """Which of the two kinds a ported task is, by the benchmark it comes from."""
    port = tomllib.loads((task_dir / 'task.toml').read_text(encoding='utf-8')).get('metadata', {}).get('orgbench_port', {})
    return SYSTEM if 'swe-marathon' in port.get('source', '') else PROGRAM


def sample(names, most=MAX_TESTS):
    """At most `most` names, evenly taken from the sorted list."""
    names = sorted(names)
    return names if len(names) <= most else [names[int(i * len(names) / most)] for i in range(most)]


def figures(answer, tests, parts):
    """The figures of one reading, or a ValueError that says what the answer lacks."""
    told = answer.get('tests') if isinstance(answer, dict) else None
    if not isinstance(told, dict):
        raise ValueError('"tests" is not an object')
    rows = {}
    for name in tests:
        row = told.get(name)
        if isinstance(row, dict) and str(row.get('main')).isdigit() and int(row['main']) <= parts:
            also = {int(x) for x in row.get('also') or [] if str(x).isdigit() and 1 <= int(x) <= parts}
            rows[name] = (int(row['main']), also - {int(row['main'])})
    if len(rows) < 0.9 * len(tests):
        raise ValueError('%d of %d tests are missing' % (len(tests) - len(rows), len(tests)))
    main = {n: sum(r[0] == n for r in rows.values()) for n in range(0, parts + 1)}
    return {'tests_read': len(rows), 'tests_per_part': main, 'outside_the_list': round(main[0] / len(rows), 3),
            'largest_part': round(max(main[n] for n in range(1, parts + 1)) / len(rows), 3),
            'parts_with_tests': sum(main[n] >= 0.05 * len(rows) for n in range(1, parts + 1)),
            'cross_tests': round(sum(bool(r[1]) for r in rows.values()) / len(rows), 3)}


def one_task(task_dir, folder, cli, model, repairs, reads):
    work = folder / 'work'
    work.mkdir(parents=True, exist_ok=True)
    record, kind = {'task': task_dir.name, 'model': model, 'problems': []}, kind_of(task_dir)
    if not (work / kind.file).exists():
        (work / kind.file).write_text(kind.material(task_dir), encoding='utf-8', newline='\n')
    text = (work / kind.file).read_text(encoding='utf-8')
    if not (folder / 'parts.json').exists():
        session, prompt, resume, rounds = str(uuid.uuid4()), kind.prompt % (part_list.MIN_PARTS, part_list.MAX_PARTS), False, []
        for number in range(repairs + 1):
            reply, cost, error = part_list.ask(cli, model, work, prompt, session, resume, folder / 'stream.jsonl')
            try:
                if error:
                    raise ValueError(error)
                answer = part_list.last_json(reply)
                problems = check_parts(answer, text, kind.file)
            except ValueError as problem:
                answer, problems = None, [str(problem)]
            rounds.append({'round': number + 1, 'cost_usd_so_far': cost, 'answer': answer, 'problems': problems})
            if not problems:
                (folder / 'parts.json').write_text(json.dumps({'task': task_dir.name, 'model': model, 'parts': answer['parts']},
                                                              indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
                (folder / 'parts.md').write_text(render(answer['parts'], kind.header).lstrip('\n'), encoding='utf-8')
                break
            prompt, resume = part_list.REPAIR % '\n'.join('- ' + p for p in problems[:30]), True
        (folder / 'rounds.json').write_text(json.dumps(rounds, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
        if problems:
            record['problems'] = problems
            return record
    parts = json.loads((folder / 'parts.json').read_text(encoding='utf-8'))['parts']
    listed = json.loads((task_dir / 'tests' / 'tests.json').read_text(encoding='utf-8'))['groups']
    tests = sample({t for g in listed.values() for t in set(g['tests']) - set(g['ignored'])})
    check = json.loads((folder / 'check.json').read_text(encoding='utf-8')) if (folder / 'check.json').exists() else {
        'task': task_dir.name, 'parts': len(parts), 'readings': []}
    for number in range(len(check['readings']) + 1, reads + 1):
        place = folder / ('check-%d' % number) / 'work'
        place.mkdir(parents=True, exist_ok=True)
        (place / kind.file).write_text(text, encoding='utf-8')
        (place / 'parts.json').write_text(json.dumps({str(n): '%s: %s' % (p['title'], p['does']) for n, p in enumerate(
            parts, 1)}, indent=1, ensure_ascii=False), encoding='utf-8')
        (place / 'tests.json').write_text(json.dumps(tests, indent=0), encoding='utf-8')
        for _ in range(3):
            reply, cost, error = part_list.ask(cli, model, place, kind.check, str(uuid.uuid4()), False, place.parent / 'stream.jsonl')
            try:
                if error:
                    raise ValueError(error)
                answer = part_list.last_json(reply)
                row = dict(figures(answer, tests, len(parts)), reading=number, cost_usd=cost)
            except ValueError as problem:
                record['problems'].append('reading %d: %s' % (number, problem))
                continue
            check['readings'].append(row)
            (place.parent / 'answer.json').write_text(json.dumps(answer, indent=0, ensure_ascii=False) + '\n', encoding='utf-8')
            break
    (folder / 'check.json').write_text(json.dumps(check, indent=1) + '\n', encoding='utf-8')
    return dict(record, parts=len(parts), readings=check['readings'])


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('tasks_dir', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--tasks', nargs='+', required=True)
    parser.add_argument('--model', default='gemini-4-hydrogen-high')
    parser.add_argument('--repairs', type=int, default=3)
    parser.add_argument('--reads', type=int, default=2)
    parser.add_argument('--workers', type=int, default=3)
    parser.add_argument('--cli', default=str(part_list.CLI))
    args = parser.parse_args(argv[1:])
    failed = 0
    with concurrent.futures.ThreadPoolExecutor(args.workers) as pool:
        jobs = {pool.submit(one_task, args.tasks_dir / t, args.out / t, args.cli, args.model, args.repairs, args.reads): t
                for t in args.tasks}
        for job in concurrent.futures.as_completed(jobs):
            try:
                r = job.result()
            except (RuntimeError, OSError, KeyError) as error:
                r = {'problems': ['%s: %s' % (type(error).__name__, error)]}
            good = len(r.get('readings') or []) >= args.reads
            failed += not good
            print('%-22s %s' % (jobs[job], '%d parts; ' % r['parts'] + ' | '.join(
                'largest %.0f %%, %d with tests, cross %.0f %%, outside %.0f %% of %d' % (
                    100 * x['largest_part'], x['parts_with_tests'], 100 * x['cross_tests'], 100 * x['outside_the_list'],
                    x['tests_read']) for x in r['readings']) if good else 'FAILED %s' % r['problems'][:3]), flush=True)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
