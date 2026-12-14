"""Does the statement give every name the hidden tests need? (evaluator side only: reads tests and reference solution)

A hidden test that calls a function, imports a module or reads a field which only the reference solution defines can be
passed by a solver only if somebody told the solver that name. In compiled languages one missing name costs every test
of the package. This program lists, for each task, the names that
  - the hidden tests use in code (comments and string literals left out), and
  - the reference solution defines in lines it adds, or a module / package that only its new files create, and
  - do not occur in the unchanged or removed lines of either patch, and are not defined by the tests themselves, and
  - the statement never mentions, and
  - with --repository, do not occur anywhere in the starting repository either (scripts/repository_words.py); a name
    that is private to its Go package (lower case) counts all the same, because the same word elsewhere says nothing
    about it.
A function that exists at the start counts as "signature NAME" when the reference solution changes its parameters, the
tests call it and the statement never mentions it (opentofu_4, 2026-12-12: the solver kept the old parameters, and no
hidden test compiled).
It also says which fail-to-pass tests such a name can cost although the solver did nothing wrong: in Go every test of
the directory, in Java, Scala and C# of the module, in Rust of the crate (nothing there compiles); in Python the test
that uses the name, or the whole file when the name is used outside the tests; elsewhere the file. `reachable` is the
share of the fail-to-pass tests without such a name, the most a solver can get without guessing.
Limits: a name that is stated with too little about its signature or place is not found, and a public name that occurs in
the repository only by coincidence counts as known. The program only reads files; it runs no test and asks no model.

Usage: python -I -S -B -X utf8 scripts/unstated_names.py TASKS_DIR OUT.json [--tasks NAME ...] [--repository DIR]
       [--show]
"""
import argparse
import gzip
import json
import re
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
from regrade import split_patch  # noqa: E402

LANGUAGE = {'.go': 'go', '.java': 'jvm', '.scala': 'jvm', '.cs': 'jvm', '.py': 'py', '.pyi': 'py', '.rs': 'rs',
            '.c': 'c', '.h': 'c', '.cpp': 'c', '.cc': 'c', '.hpp': 'c', '.ts': 'ts', '.tsx': 'ts', '.js': 'ts',
            '.php': 'php', '.phpt': 'php', '.inc': 'php'}
WORD = re.compile(r'[A-Za-z_]\w*')
KEYWORDS = set('''return new throw else if while for case assert switch catch synchronized import package using namespace
goto defer range select break continue yield await default func function def class struct interface enum trait impl
var let const val type static final public private protected internal abstract override virtual void int long short
byte char float double boolean bool string String Object object null nil None True False true false this self super
async fn pub use mod crate where match extern unsafe dyn ref mut in is not and or lambda with from as try finally
raise pass del global nonlocal extends implements throws instanceof error any chan map go fallthrough'''.split())
JVM_WORDS = (r'(?:(?:public|protected|private|internal|static|final|abstract|default|synchronized|native|override|'
             r'virtual|sealed|async|implicit|lazy|partial|readonly|extern|unsafe|volatile|transient|const|new)\s+)')


def language(path):
    return LANGUAGE.get(Path(path).suffix)


def code_only(text, lang):
    """The text without comments and string literals (approximate: strings within one line, block comments whole)."""
    if lang == 'py':
        text = re.sub(r'("""|\'\'\').*?\1', ' ', text, flags=re.S)
        return re.sub(r'#.*', ' ', re.sub(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'', ' ', text))
    text = re.sub(r'/\*.*?\*/', ' ', text, flags=re.S)
    text = re.sub(r'`[^`]*`', ' ', text) if lang in ('go', 'ts') else text
    return re.sub(r'//.*', ' ', re.sub(r'"(?:\\.|[^"\\\n])*"', ' ', text))


def lines_of(piece):
    """(sign, line) for the body of one file's patch; a hunk header gives its scope line with sign '@'."""
    out, body = [], False
    for line in piece.splitlines():
        if line.startswith('@@'):
            body = True
            out.append(('@', line.split('@@', 2)[-1].strip()))
        elif body and line[:1] in ('+', '-', ' ', ''):
            out.append((line[:1] or ' ', line[1:]))
    return out


def go_names(lines):
    scope = None
    for sign, line in lines:
        if re.match(r'\S', line):
            scope = None
            m = re.match(r'type\s+\w+(?:\[.*\])?\s+(struct|interface)\b', line) or re.match(r'(const|var|type)\s*\(', line)
            if m and not re.search(r'\}\s*$', line):
                scope = m.group(1)
        if sign != '+':
            continue
        m = re.match(r'func\s+(?:\([^)]*\)\s*)?(\w+)|(?:type|const|var)\s+(\w+)', line)
        if m:
            yield m.group(1) or m.group(2)
        elif scope and line.startswith('\t') and not line.startswith('\t\t'):
            m = re.match(r'\t(\w+(?:,\s*\w+)*)' + (r'\(' if scope == 'interface' else r'(?:\s|$)'), line)
            yield from re.split(r',\s*', m.group(1)) if m else ()


def jvm_names(lines):
    for sign, line in lines:
        if sign != '+' or re.match(r'\s*(\*|//|/\*|@\w+\s*$)', line):
            continue
        for m in re.finditer(r'\b(?:class|interface|enum|record|object|trait|struct|delegate|def|val)\s+(\w+)', line):
            yield m.group(1)
        m = re.match(r'\s*(?:@\w+(?:\([^)]*\))?\s+)*' + JVM_WORDS + r'*(?:<[^>]+>\s+)?([\w.<>\[\],? ]+?)\s+(\w+)\s*\(', line)
        if m and m.group(1).strip() and m.group(1).split()[0] not in KEYWORDS - {'void', 'int', 'long', 'short', 'byte', 'char', 'float',
                                                         'double', 'boolean', 'bool', 'string', 'String', 'Object'}:
            yield m.group(2)
        m = re.match(r'\s*' + JVM_WORDS + r'+[\w.<>\[\],? ]+?\s+(\w+)\s*(?:=|;|\{)', line)
        if m:
            yield m.group(1)
        m = re.match(r'\s+([A-Z][A-Z0-9_]+)\s*(?:\(.*)?[,;]?\s*$', line)
        if m:
            yield m.group(1)


def py_names(lines):
    inside_def = False
    for sign, line in lines:
        m = re.match(r'\s*(?:async\s+)?def\s+(\w+)', line)
        if m:
            inside_def = True
        if sign == '+':
            if m:
                yield m.group(1)
            c = re.match(r'\s*class\s+(\w+)|(?: {4})?(\w+)\s*(?::[^=]+)?=(?!=)', line)
            if c:
                yield c.group(1) or c.group(2)
            yield from re.findall(r'\bself\.(\w+)\s*=(?!=)', line)
            if inside_def:
                yield from re.findall(r'(?:^\s*|[(,]\s*)\*{0,2}(\w+)\s*(?::[^,=)]+)?\s*(?==|,|\)|$)', line.split('->')[0])
        if inside_def and re.search(r'\)\s*(->.*)?:\s*(#.*)?$', line):
            inside_def = False


def c_names(lines):
    clinic = False
    for sign, line in lines:
        if 'clinic input]' in line or 'clinic start generated' in line:
            clinic = 'clinic input]' in line
        if sign != '+':
            continue
        if clinic:
            m = re.match(r'(?:@\w+\s*)?([\w.]+)(?:\s+as\s+\w+)?\s*(?:->.*)?$', line)
            if m:
                yield m.group(1).rsplit('.', 1)[-1]
            m = re.match(r'\s+(\w+)(?:\s+as\s+\w+)?\s*:', line)
            if m:
                yield m.group(1)
        yield from re.findall(r'"([A-Za-z_]\w*)"', line)
        m = re.match(r'(?:[\w*]+\s+)*\*?(\w+)\(|#\s*define\s+(\w+)|.*\b(?:struct|enum|class|union)\s+(\w+)|\}\s*(\w+);', line)
        if m:
            yield next(x for x in m.groups() if x)
        m = re.match(r'\s*(?:ZEND|PHP)_(?:FUNCTION|METHOD|NAMED_FUNCTION|FE|ME|FALIAS)\(([\w, ]+)', line)
        if m:
            yield from re.split(r',\s*', m.group(1).strip())


def rs_names(lines):
    for sign, line in lines:
        if sign != '+':
            continue
        for m in re.finditer(r'\b(?:fn|struct|enum|trait|type|const|static|mod|union)\s+(\w+)|macro_rules!\s*(\w+)', line):
            yield m.group(1) or m.group(2)
        m = re.match(r'\s+pub(?:\([^)]*\))?\s+(\w+)\s*:|\s{4}([A-Z]\w*)\s*(?:[,({]|$)', line)
        if m:
            yield m.group(1) or m.group(2)


def ts_names(lines):
    for sign, line in lines:
        if sign == '+':
            for m in re.finditer(r'\b(?:function|class|interface|type|enum|const|let|namespace|module|trait)\s+(\w+)', line):
                yield m.group(1)
            m = re.match(r'\s+(?:(?:public|private|protected|static|readonly|abstract|async)\s+)*(\w+)\??\s*[:(]', line)
            if m:
                yield m.group(1)


SIGNATURE = {'go': r'^func\s+(?:\([^)]*\)\s*)?(\w+)(?:\[[^\]]*\])?\((.*)$', 'py': r'^\s*(?:async\s+)?def\s+(\w+)\((.*)$',
             'rs': r'^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+(\w+)(?:<[^(]*>)?\((.*)$',
             'jvm': r'^\s*' + JVM_WORDS + r'+(?:<[^>]+>\s+)?[\w.<>\[\],? ]+?\s+(\w+)\((.*)$'}


def changed_signatures(pieces):
    """Functions whose parameters the patch changes: name -> file. A declaration over several lines is read to its
    closing parenthesis; a name with several declarations in a file counts only when none of them stays."""
    out = {}
    for _, path, piece in pieces:
        pattern = SIGNATURE.get(language(path))
        if not pattern:
            continue
        seen = {'-': {}, '+': {}}
        lines = lines_of(piece)
        for side in seen:
            mine = [x for s, x in lines if s in (side, ' ')]
            marks = [s for s, x in lines if s in (side, ' ')]
            for number, line in enumerate(mine):
                m = re.match(pattern, line)
                if not m:
                    continue
                text, depth, touched = '', 1, marks[number] == side
                for offset, more in enumerate([m.group(2)] + mine[number + 1:number + 40]):
                    touched = touched or (offset > 0 and marks[number + offset] == side)
                    for char in more:
                        depth += (char == '(') - (char == ')')
                        if depth == 0:
                            break
                        text += char
                    if depth == 0:
                        break
                seen[side].setdefault(m.group(1), set()).add((re.sub(r'[\s,]+', ' ', text).strip(), touched))
        for name, before in seen['-'].items():
            after = seen['+'].get(name)
            if after and {t for t, _ in before}.isdisjoint({t for t, _ in after}) and len(name) > 2:
                out[name] = path
    return out


NAMES = {'go': go_names, 'jvm': jvm_names, 'py': py_names, 'c': c_names, 'rs': rs_names, 'ts': ts_names, 'php': ts_names}


def defined(pieces, sign='+'):
    """name -> the first line that defines it, over the code files of a patch."""
    out = {}
    for _, path, piece in pieces:
        lang = language(path)
        if lang:
            lines = [('+' if s == sign else '-' if s == '+' else s, x) for s, x in lines_of(piece)]
            for name in NAMES[lang](lines):
                if name and len(name) > 2 and name not in KEYWORDS:
                    out.setdefault(name, path)
    return out


def unit_of(path):
    """The compile unit of a test file: what stops building when the file does not compile."""
    path, lang = Path(path), language(path)
    if lang == 'go':
        return path.parent.as_posix()
    text = path.as_posix()
    if lang == 'jvm' and '/src/' in text:
        return text.split('/src/')[0]
    if lang == 'rs':
        return re.split(r'/(?:src|tests|benches)/', text)[0]
    return text


def module_paths(pieces, folders=None):
    """Modules and packages that exist only through new files: dotted path (Go: directory) -> file. folders: the
    directories of the starting repository, when known; a Go directory among them is not new."""
    out = {}
    for _, path, piece in pieces:
        if '\nnew file mode' not in piece:
            continue
        if path.endswith('.go') and not path.startswith('vendor/'):
            folder = Path(path).parent.as_posix()
            if folders is not None and folder not in folders:
                out.setdefault(folder, path)
        posix = path
        if posix.endswith('.py') and not posix.endswith('__init__.py'):
            out[re.sub(r'^(?:src|Lib|lib)/', '', posix)[:-3].replace('/', '.')] = path
        m = re.search(r'^\+package\s+([\w.]+);?\s*$', piece, re.M) if language(path) == 'jvm' else None
        if m:
            out[m.group(1) + '.' + Path(path).stem] = path
    return out


def local_names(code, lang):
    """Variables that the test code declares for itself. A Python keyword argument (`name=value`, no spaces) is not one."""
    patterns = {'go': (r'((?:\w+\s*,\s*)*\w+)\s*:=', r'\bvar\s+(\w+)'),
                'py': (r'(?m)^\s*((?:\w+\s*,\s*)*\w+)\s+=\s', r'\bfor\s+((?:\w+\s*,\s*)*\w+)\s+in\b', r'\bas\s+(\w+)'),
                'jvm': (r'(?m)^\s*(?:final\s+)?[\w.<>\[\],? ]+\s(\w+)\s*(?:=[^=]|;)', r'\(\s*(\w+)\s*->', r'(\w+)\s*:\s*\w+\)'),
                }.get(lang, ())
    return {w for p in patterns for found in re.findall(p, code) for w in WORD.findall(found)}


def python_uses(lines, name):
    """The tests of a Python file whose added lines use the name, or None when it is used outside the tests."""
    word, inside, tests, waiting = re.compile(r'\b%s\b' % re.escape(name)), None, set(), False
    for sign, line in lines:
        m = re.match(r'(\s*)(?:async\s+)?def\s+(\w+)|(\s*)class\s+\w+|\S', line)
        if sign == '@' or m:
            found = re.search(r'\bdef\s+(test\w*)', line)
            inside = found.group(1) if found else None
            if found and waiting:
                tests.add(inside)
            waiting = False
        if sign == '+' and word.search(code_only(line, 'py')):
            if re.match(r'\s*@', line):
                waiting = True          # a decorator belongs to the test below it
            elif inside:
                tests.add(inside)
            else:
                return None
    return tests


def place(test, files):
    """The hidden test files that hold a fail-to-pass test: files is path -> added and unchanged text. The evidence
    is tried in this order: a path in the test's id, a Go package, a dotted module, a file named like a part of the
    id, the id's own last names in the text. Empty when nothing fits (a test that was there before and is unchanged)."""
    segments = [s for s in re.split(r'::|#', test) if s]
    head = segments[0]
    hit = [f for f in files if any(f == s or f.endswith('/' + s) for s in segments)]
    if hit:
        return hit
    folders = {f: Path(f).parent.as_posix() for f in files if f.endswith('.go')}
    hit = [f for f, d in folders.items() if head.endswith('/' + d) or d == head or d.endswith('/' + head)]
    if hit:
        longest = max(len(folders[f]) for f in hit)
        return [f for f in hit if len(folders[f]) == longest]
    parts = head.split('.')
    for n in range(len(parts), 1, -1):
        module = '/'.join(parts[:n])
        hit = [f for f in files if f.endswith('.py') and ('/' + f[:-3]).endswith('/' + module)]
        if hit:
            return hit
    words = [w for s in segments for w in re.split(r'[./:\[\] ]', s) if len(w) > 3]
    hit = [f for f in files if Path(f).stem in words]
    if hit:
        return hit
    for word in reversed(words):
        hit = [f for f, content in files.items() if re.search(r'\b%s\b' % re.escape(word), content)]
        if hit:
            return hit
    return []


def audit(task_dir, repository=None):
    private = task_dir / 'tests' / 'private'
    read = lambda p: p.read_text(encoding='utf-8', errors='replace')
    tests = [x for f in ('eval_helpers.patch', 'eval_tests.patch', 'eval_tests_aug.patch') if (private / f).exists()
             for x in split_patch(read(private / f))]
    reference = split_patch(read(task_dir / 'solution' / 'solution.patch'))
    statement = read(task_dir / 'instruction.md')
    said, words, folders = set(WORD.findall(statement)), set(), None
    if repository:
        entries = {k: gzip.open(repository / ('%s.%s.gz' % (task_dir.name, k)), 'rt', encoding='utf-8').read().splitlines()
                   for k in ('words', 'files')}
        words, folders = set(entries['words']), {Path(f).parent.as_posix() for f in entries['files']}
    old = {w for _, path, piece in tests + reference if language(path)
           for s, line in lines_of(piece) if s in ' -@' for w in WORD.findall(line)}
    new = {n: p for n, p in defined(reference).items() if n not in old}
    own = set(defined(tests))
    changed = {n: p for n, p in changed_signatures(reference).items() if n not in own}
    files, needed, python = {}, {}, {}
    modules = module_paths(reference, folders)
    for _, path, piece in tests:
        lang = language(path)
        if not lang:
            continue
        unit = unit_of(path)
        if lang == 'py':
            python[path] = lines_of(piece)
        files[path] = '\n'.join(x for s, x in lines_of(piece) if s in '+ ')
        text = '\n'.join(x for s, x in lines_of(piece) if s == '+')
        if path.endswith('.phpt'):
            text = text.split('--EXPECT')[0]
        code = code_only(text, lang)
        own |= local_names(code, lang)
        for name in set(WORD.findall(code)) & set(new):
            needed.setdefault(name, {}).setdefault(unit, next(
                (x.strip()[:160] for x in code.splitlines() if re.search(r'\b%s\b' % re.escape(name), x)), ''))
        for name in set(re.findall(r'\b(\w+)\s*\(', code)) & set(changed):
            needed.setdefault('signature ' + name, {}).setdefault(unit, next(
                (x.strip()[:160] for x in code.splitlines() if re.search(r'\b%s\s*\(' % re.escape(name), x)), ''))
        for module, source in modules.items():
            if lang == 'go' and source.endswith('.go'):
                imports = re.findall(r'"([\w./-]+)"', text)
                if unit == module or any(i == module or i.endswith('/' + module) for i in imports):
                    needed.setdefault('module ' + module, {}).setdefault(unit, source)
            elif re.search(r'\b%s\b' % re.escape(module), code) or (
                    lang == 'py' and re.search(r'from\s+%s\s+import\s+.*\b%s\b' % tuple(
                        map(re.escape, module.rpartition('.')[::2])), code)):
                needed.setdefault('module ' + module, {}).setdefault(unit, source)
    unstated = {}
    for name, where in needed.items():
        if name.startswith('module '):
            module = name.split(' ', 1)[1]
            package = module.rsplit('.', 1)[0]
            paths = (module, module.replace('.', '/'), where[next(iter(where))])
            # a new Go directory: its last name is enough, the repository's layout gives the rest (pkg/proxy/<backend>)
            stated = any(p in statement for p in paths) or (paths[2].endswith('.go') and Path(module).name in said) or (
                language(paths[2]) == 'jvm' and (package in statement or package.replace('.', '/') in statement))
        elif name.startswith('signature '):
            stated = name.split(' ', 1)[1] in said
        else:
            inner = new[name].endswith('.go') and name[0].islower()      # private to its Go package
            stated = name in said or name in own or (name in words and not inner)
        if not stated:
            unstated[name] = {'defined_in': where[next(iter(where))] if name.startswith('module ') else
                              changed[name.split(' ', 1)[1]] if name.startswith('signature ') else new[name],
                              'used_by': where}
    spec = json.loads(read(private / 'spec.json'))
    augmented = spec.get('augmented') or {}
    wanted = dict.fromkeys(list(spec.get('fail_to_pass') or []) + list(augmented.get('fail_to_pass') or []))
    placed = {t: sorted({unit_of(f) for f in place(t, files)}) for t in wanted}
    graded = {u for units in placed.values() for u in units}
    blocked = set()
    for name in list(unstated):
        units = graded & set(unstated[name]['used_by'])
        lost = set()
        for unit in units:
            here = {t for t, where in placed.items() if unit in where}
            if unit in python and not name.startswith('module '):
                uses = python_uses(python[unit], name.removeprefix('signature '))
                here = here if uses is None else {t for t in here if re.split(r'[.:]', t.split('[')[0])[-1] in uses}
            lost |= here
        unstated[name]['tests_lost'] = len(lost)
        blocked |= lost
        if not lost:                    # only in hidden tests that no fail-to-pass test depends on
            del unstated[name]
    return {'task': task_dir.name, 'fail_to_pass': len(placed), 'not_placed': sum(not u for u in placed.values()),
            'needed': len(needed), 'unstated': unstated, 'blocked': sorted(blocked),
            'reachable': round(1 - len(blocked) / max(1, len(placed)), 3), 'repository_read': bool(repository)}


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('tasks_dir', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--tasks', nargs='*')
    parser.add_argument('--repository', type=Path, help='folder of scripts/repository_words.py; a task without its '
                        'lists there is judged without them')
    parser.add_argument('--show', action='store_true')
    args = parser.parse_args(argv[1:])
    names = args.tasks or sorted(p.name for p in args.tasks_dir.iterdir() if (p / 'tests' / 'private').is_dir())
    rows = []
    for name in names:
        known = args.repository and all((args.repository / ('%s.%s.gz' % (name, k))).exists() for k in ('words', 'files'))
        row = audit(args.tasks_dir / name, args.repository if known else None)
        rows.append(row)
        print('%-16s needed %3d, unstated %3d; reachable %5.1f %% of %3d fail-to-pass tests%s%s' % (
            name, row['needed'], len(row['unstated']), 100 * row['reachable'], row['fail_to_pass'],
            ' (%d not placed)' % row['not_placed'] if row['not_placed'] else '',
            '' if row['repository_read'] or not row['unstated'] else '  [repository not read]'), flush=True)
        if args.show:
            for k, v in sorted(row['unstated'].items()):
                print('     %-44s %-70s %s' % (k[:44], v['defined_in'][-70:], next(iter(v['used_by'].values()))[:90]))
    args.out.write_text(json.dumps(rows, indent=1) + '\n', encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
