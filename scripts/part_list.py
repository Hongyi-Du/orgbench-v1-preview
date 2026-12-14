"""Write the part list of a task for an organization, from the task's public statement alone.

Rules for turning a single-agent task into an organization task (2026-11-11): add only a list of parts;
the statement, the tests and the grading stay as they are; give no interface, no file and no order; every part is
released at once. The list must not follow the reference solution, so this script opens exactly one file of the task,
instruction.md, and the model that writes the list sees a copy of that file and nothing else.

Per task:
  write    a model (default Gemini 4 Carbon through bin/agy_member.py, in a folder that holds only statement.md) returns
           4 to 8 parts: a title, one sentence, the statement sections the part comes from and one to three quotes;
  check    a program (check_parts) refuses the list unless every section is a heading of the statement, every quote
           stands in the statement word for word, every code name in the list occurs in the statement, every heading is
           used or listed as background, the sentences are short, and the text gives no order between parts;
  repair   the problems go back to the model, at most --repairs times;
  render   parts.json and parts.md (the block that converted_statement puts behind the statement).

Usage: python -I -S -B -X utf8 scripts/part_list.py TASKS_DIR OUT_DIR --tasks NAME [NAME ...] [--workers 4]
       [--model gemini-4-carbon-high] [--repairs 3] [--cli PATH]
A task with a parts.json in OUT_DIR is skipped. Exit code 1 when a task has no accepted list.
"""
import argparse
import concurrent.futures
import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / 'bin' / 'agy_member.py'
MIN_PARTS, MAX_PARTS, MAX_WORDS = 4, 8, 28
ORDER = re.compile(r'\bparts? \d|\bsteps? \d|\bphase \d|\bdepends? on (?:the )?(?:other|previous|next|first|last)\b|'
                   r'\b(?:other|previous|next|earlier|later) parts?\b|^(?:first|then|next|after that|finally)\b', re.I)
CODE = re.compile(r'`([^`]+)`|(?:(?<=[\s(\[,;:"\x27])|^)(--?[A-Za-z][\w-]*)|(?<![\w`])('
                  r'[A-Za-z_]\w*(?:(?:\.|::|/|->|#)[A-Za-z_]\w*)+(?:\(\))?|'
                  r'[A-Za-z_]\w*\(\)|[a-z]+[A-Z]\w*|[A-Z][a-z0-9]+[A-Z]\w*|\w+_\w+)')

PROMPT = """You split one feature proposal into parts for a team of software engineers who will implement it together, all
at the same time, in an existing code base. The proposal is in `statement.md` in your folder. Read all of it. You have
nothing else, and you need nothing else: do not use what you may remember about how this feature was really built.

Return one JSON object and nothing after it:

{"parts": [{"title": "...", "does": "...", "sections": ["..."], "quotes": ["..."]}, ...],
 "background": ["..."]}

Rules:
- %d to %d parts. Together they cover everything the proposal asks to have built: behaviour, public interfaces,
  configuration, compatibility and migration. Do not make a part of writing tests (the team hands in no tests) or of
  documentation (it belongs to the part it documents).
- Each part is one responsibility that one engineer can own. Make the parts as equal in work as the proposal lets you
  judge: split what is large, join what is small. A part says which piece of the feature it is, not how to build it.
- "title": at most 8 words. "does": one plain sentence of at most 25 words that says what the part is responsible for.
  Do not retell details (names of options, default values, error cases): the engineers have the proposal.
- Use only names that stand in the proposal. Do not name files, packages, classes, functions or options that the
  proposal does not name, and do not propose interfaces between parts.
- Give no order: do not say that a part comes first, or that it needs another part.
- "sections": the headings of the proposal the part comes from, copied exactly, without the # signs. When the proposal
  has too few headings to tell the parts apart, name the nearest heading above the text.
- "quotes": one to three passages of the proposal, at least five words each, copied word for word, that ask for what the
  part delivers.
- "background": every other heading, i.e. those with nothing to build (motivation, background, rejected alternatives,
  future work, examples that are covered elsewhere). Every heading of the proposal is either in a part or here.
"""
REPAIR = """A program checked your answer and refused it:

%s

Correct these points and return the whole JSON object again, with the same rules, and nothing after it."""
HEADER = """

---

# Parts

The proposal above is one deliverable. It is graded as a whole, on the final state of the source tree. For dividing the
work it can be seen as the following %d parts. The list adds no requirement and fixes no interface, file or order;
whatever the proposal asks for and the list does not mention still counts.

"""


def headings(statement):
    """The headings of the proposal: those behind the statement's fixed opening (its first `---` line), outside code
    fences, without the # signs."""
    body = statement.split('\n---\n', 1)[-1]
    found, fence = [], None
    for line in body.splitlines():
        mark = re.match(r'\s*(```+|~~~+)', line)
        if mark:
            fence = None if fence and mark.group(1).startswith(fence) else (fence or mark.group(1)[:3])
        elif fence is None:
            head = re.match(r'#{1,6}\s+(.+?)\s*#*\s*$', line)
            if head:
                found.append(head.group(1))
    return found


def plain(text):
    """Text for word-for-word comparison: no Markdown emphasis or escapes, one kind of quotation mark, single spaces."""
    text = re.sub(r'\\([\\`*_{}\[\]()#+.!<>|-])', r'\1', text)
    text = text.translate({0x2018: "'", 0x2019: "'", 0x201c: '"', 0x201d: '"', 0xa0: ' ', 0x2011: '-'})
    text = re.sub(r'(?<!\w)_+|_+(?!\w)|[*`]+', '', text)
    return re.sub(r'\s+', ' ', text).strip()


def heading_key(text):
    """A heading for comparison. A heading may itself begin with # (an issue number: "#8217: Syntax"), so the signs are
    dropped on both sides."""
    return plain(str(text)).lstrip('# ')


def code_names(text):
    return [next(name for name in found if name).strip() for found in CODE.findall(text)]


def check_parts(answer, statement):
    """The problems of a model answer against the statement; an empty list accepts it."""
    problems = []
    parts = answer.get('parts') if isinstance(answer, dict) else None
    if not isinstance(parts, list) or not all(isinstance(p, dict) for p in parts):
        return ['"parts" is not a list of objects']
    if not MIN_PARTS <= len(parts) <= MAX_PARTS:
        problems.append('%d parts; %d to %d are allowed' % (len(parts), MIN_PARTS, MAX_PARTS))
    heads = headings(statement)
    known = {heading_key(h) for h in heads}
    text = plain(statement.split('\n---\n', 1)[-1])
    lower = text.lower()
    used = set()
    for number, part in enumerate(parts, 1):
        for key, kind in (('title', str), ('does', str), ('sections', list), ('quotes', list)):
            if not isinstance(part.get(key), kind) or not part[key]:
                problems.append('part %d: "%s" is missing or empty' % (number, key))
        if problems and any(p.startswith('part %d: "' % number) for p in problems):
            continue
        if len(part['title'].split()) > 12:
            problems.append('part %d: the title has more than 8 words' % number)
        if len(part['does'].split()) > MAX_WORDS:
            problems.append('part %d: "does" has %d words; at most 25' % (number, len(part['does'].split())))
        for section in part['sections']:
            if heading_key(section) not in known:
                problems.append('part %d: no heading of the proposal reads "%s"' % (number, section))
            used.add(heading_key(section))
        for quote in part['quotes']:
            if len(plain(str(quote)).split()) < 5:
                problems.append('part %d: the quote "%s" has fewer than five words' % (number, quote))
            elif plain(str(quote)).lower() not in lower:
                problems.append('part %d: the proposal does not contain the quote "%s"' % (number, quote))
        for name in code_names(part['title'] + ' ' + part['does']):
            if plain(name).rstrip('()').lower() not in lower:
                problems.append('part %d: the name "%s" does not stand in the proposal' % (number, name))
        if ORDER.search(part['title']) or ORDER.search(part['does']):
            problems.append('part %d: the text refers to other parts or gives an order' % number)
    background = answer.get('background') or []
    for section in background:
        if heading_key(section) not in known:
            problems.append('background: no heading of the proposal reads "%s"' % section)
        used.add(heading_key(section))
    missing = [h for h in heads if heading_key(h) not in used]
    if missing:
        problems.append('headings that are in no part and not in "background": %s' % '; '.join(missing))
    titles = [p.get('title') for p in parts]
    if len(set(titles)) != len(titles):
        problems.append('two parts have the same title')
    return problems


def last_json(text):
    """The last top-level JSON object in a model's reply."""
    decoder, found, index = json.JSONDecoder(), None, 0
    while True:
        index = text.find('{', index)
        if index < 0:
            break
        try:
            found, end = decoder.raw_decode(text, index)
            index = end
        except ValueError:
            index += 1
    if not isinstance(found, dict):
        raise ValueError('no JSON object in the reply')
    return found


def render(parts):
    return HEADER % len(parts) + '\n'.join('%d. **%s**: %s' % (n, p['title'].strip().rstrip('.:'), p['does'].strip())
                                           for n, p in enumerate(parts, 1)) + '\n'


def converted_statement(statement, parts):
    """The organization task's instruction.md: the original statement, unchanged, and the part list behind it."""
    return statement.rstrip('\n') + render(parts)


def ask(cli, model, folder, prompt, session, resume, log, timeout=1800):
    """One model turn in `folder`; returns (reply text, cost, error)."""
    cmd = [sys.executable, '-I', '-S', '-B', '-X', 'utf8', str(cli), '--model', model] + (
        ['--resume', session] if resume else ['--session-id', session])
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0
    try:
        done = subprocess.run(cmd, input=prompt.encode('utf-8'), capture_output=True, cwd=str(folder), timeout=timeout,
                              creationflags=flags, env=dict(os.environ, ORGBENCH_AGY_ROLE='reader'))
    except subprocess.TimeoutExpired:
        return '', None, 'no answer within %d s' % timeout
    with open(log, 'ab') as out:
        out.write(done.stdout)
    result = None
    for line in done.stdout.decode('utf-8', 'replace').splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get('type') == 'result':
            result = event
    if result is None:
        return '', None, 'no result (exit %s): %s' % (done.returncode, done.stderr.decode('utf-8', 'replace')[-300:])
    if result.get('is_error'):
        return '', result.get('total_cost_usd'), str(result.get('result'))[:500]
    return str(result.get('result') or ''), result.get('total_cost_usd'), None


def write_list(task_dir, out, cli, model, repairs):
    """One task: returns its record; out/<task>/ gets statement.md (in work/), rounds.json, parts.json and parts.md."""
    started = time.time()
    folder = out / task_dir.name
    work = folder / 'work'
    work.mkdir(parents=True, exist_ok=True)
    statement = (task_dir / 'instruction.md').read_text(encoding='utf-8')
    (work / 'statement.md').write_text(statement.split('\n---\n', 1)[-1], encoding='utf-8')
    record = {'task': task_dir.name, 'model': model, 'rounds': [], 'accepted': False}
    session, prompt, resume = str(uuid.uuid4()), PROMPT % (MIN_PARTS, MAX_PARTS), False
    for number in range(repairs + 1):
        reply, cost, error = ask(cli, model, work, prompt, session, resume, folder / 'stream.jsonl')
        row = {'round': number + 1, 'cost_usd_so_far': cost}
        record['rounds'].append(row)
        if error:
            row['error'] = error
            break
        try:
            answer = last_json(reply)
            row['answer'] = answer
            row['problems'] = check_parts(answer, statement)
        except ValueError as problem:
            row['problems'] = [str(problem)]
        if not row['problems']:
            record['accepted'] = True
            (folder / 'parts.json').write_text(json.dumps({'task': task_dir.name, 'model': model, 'parts': answer['parts'],
                                                           'background': answer.get('background') or []}, indent=1,
                                                          ensure_ascii=False) + '\n', encoding='utf-8')
            (folder / 'parts.md').write_text(render(answer['parts']).lstrip('\n'), encoding='utf-8')
            break
        prompt, resume = REPAIR % '\n'.join('- ' + p for p in row['problems'][:30]), True
    record['seconds'] = round(time.time() - started, 1)
    (folder / 'rounds.json').write_text(json.dumps(record, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    return record


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('tasks_dir')
    parser.add_argument('out_dir')
    parser.add_argument('--tasks', nargs='+', required=True)
    parser.add_argument('--model', default='gemini-4-carbon-high')
    parser.add_argument('--repairs', type=int, default=3)
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--cli', default=str(CLI))
    args = parser.parse_args(argv[1:])
    out = Path(args.out_dir)
    todo = [t for t in args.tasks if not (out / t / 'parts.json').exists()]
    failed = 0
    with concurrent.futures.ThreadPoolExecutor(args.workers) as pool:
        jobs = {pool.submit(write_list, Path(args.tasks_dir) / t, out, args.cli, args.model, args.repairs): t
                for t in todo}
        for job in concurrent.futures.as_completed(jobs):
            record = job.result()
            failed += not record['accepted']
            last = record['rounds'][-1]
            print('%s: %s after %d round(s), %.0f s%s' % (
                record['task'], '%d parts' % len(last['answer']['parts']) if record['accepted'] else 'NOT ACCEPTED',
                len(record['rounds']), record['seconds'],
                '' if record['accepted'] else '; ' + str(last.get('error') or last.get('problems'))[:300]), flush=True)
    print('done: %d of %d accepted, %d were there already' % (len(todo) - failed, len(todo), len(args.tasks) - len(todo)))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
