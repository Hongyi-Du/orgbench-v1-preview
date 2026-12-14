"""Harness repository: the working method and pipeline the solving members use, versioned with git.

The runner reads four things from a harness version:
- member.md: text given to every member before the task text (working method, priorities, how to finish);
- pipeline.json: the switches in SWITCHES (people, roles, continuation, turns, and the optional finance and audit
  departments);
- tools/: up to 20 files / 200 KB, copied into the environment at /orgbench/tools/ before the members start;
- rules.json (optional): the organization's standing rules, shown to members and enforced on their commands
  (orgbench_preview/rules.py; the bureaucracy modes).
NOTES.md is the improver's own notebook; it is never shown to members.
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / 'harness_template'
SWITCHES = ('members', 'roles', 'max_continues', 'continue_prompt', 'max_turns', 'departments')
MAX_MEMBERS = 8
OPTIONAL_DEPARTMENTS = ('finance', 'audit')
MAX_DEPARTMENT_MEMBERS = 2
TOOLS_MAX_FILES = 20
TOOLS_MAX_BYTES = 200 * 1024
RULE_LINE = re.compile(r'^\s*(?:[-*+]|\d+[.)])\s+\S')


def git(repo, *args: str) -> str:
    return subprocess.run(['git', '-C', str(repo)] + list(args), capture_output=True, text=True, check=True,
                          encoding='utf-8').stdout


def init(repo: str | Path, template: str | Path = TEMPLATE, message: str = 'H0: empty working method, one member, '
         'no continues') -> str:
    """Create a harness repository from a template folder; returns the first commit."""
    repo = Path(repo)
    if repo.exists() and any(repo.iterdir()):
        raise FileExistsError('harness repository %s already exists and is not empty' % repo)
    shutil.copytree(template, repo, dirs_exist_ok=True)
    # .agents/: an agy improver's workspace setup (bin/agy_member.py); COMMIT_MESSAGE.txt: its commit message, read
    # and removed by the runner (improver.commit_edits). Neither belongs to a harness version.
    (repo / '.gitignore').write_text('.feedback/\n.agents/\nCOMMIT_MESSAGE.txt\n', encoding='utf-8')
    subprocess.run(['git', 'init', '-q', '-b', 'main', str(repo)], check=True)
    for key, value in (('core.autocrlf', 'false'), ('user.name', 'improver'), ('user.email', 'improver@localhost')):
        git(repo, 'config', key, value)
    git(repo, 'add', '-A')
    git(repo, 'commit', '-q', '-m', message)
    return head(repo)


def head(repo) -> str:
    return git(repo, 'rev-parse', 'HEAD').strip()


def dirty(repo) -> bool:
    return bool(git(repo, 'status', '--porcelain').strip())


def load_pipeline(text: str | None) -> tuple[dict, list[str]]:
    """Parse and check pipeline.json text; returns (clean values, errors). Bad values fall back to safe defaults."""
    errors = []
    try:
        value = json.loads(text) if text else {}
    except ValueError as error:
        return default_pipeline(), ['pipeline.json is not valid JSON: %s' % error]
    if not isinstance(value, dict):
        return default_pipeline(), ['pipeline.json must be an object']
    unknown = sorted(set(value) - set(SWITCHES))
    if unknown:
        errors.append('unknown keys: %s' % ', '.join(unknown))
    members = value.get('members', 1)
    if not isinstance(members, int) or isinstance(members, bool) or not 1 <= members <= MAX_MEMBERS:
        errors.append('members must be 1 to %d' % MAX_MEMBERS)
        members = 1
    roles = value.get('roles', [])
    if not isinstance(roles, list) or len(roles) > members or not all(
            isinstance(r, str) and len(r) <= 2000 for r in roles):
        errors.append('roles must be a list of at most `members` strings of at most 2,000 characters')
        roles = []
    continues = value.get('max_continues', 0)
    if not isinstance(continues, int) or isinstance(continues, bool) or not 0 <= continues <= 3:
        errors.append('max_continues must be 0 to 3')
        continues = 0
    prompt = value.get('continue_prompt', '')
    if not isinstance(prompt, str) or len(prompt) > 2000 or (continues > 0 and not str(prompt).strip()):
        errors.append('continue_prompt must be text of at most 2,000 characters, required when max_continues > 0')
        prompt, continues = '', 0
    turns = value.get('max_turns')
    if turns is not None and (not isinstance(turns, int) or isinstance(turns, bool) or not 20 <= turns <= 400):
        errors.append('max_turns must be null or 20 to 400')
        turns = None
    departments, department_errors = clean_departments(value.get('departments', {}))
    errors += department_errors
    return {'members': members, 'roles': roles, 'max_continues': continues, 'continue_prompt': prompt,
            'max_turns': turns, 'departments': departments}, errors


def clean_departments(value) -> tuple[dict, list[str]]:
    """pipeline.json `departments`: {"finance": 1, "audit": {"members": 1, "role": "..."}} -> {name: {members,
    role}} for departments with members; bad entries are dropped with an error."""
    if value in (None, {}):
        return {}, []
    if not isinstance(value, dict):
        return {}, ['departments must be an object such as {"finance": 1, "audit": 1}']
    clean, errors = {}, []
    for name, spec in value.items():
        if name not in OPTIONAL_DEPARTMENTS:
            errors.append('departments: unknown department %r (optional departments: %s)' % (
                name, ', '.join(OPTIONAL_DEPARTMENTS)))
            continue
        if isinstance(spec, int) and not isinstance(spec, bool):
            spec = {'members': spec}
        if not isinstance(spec, dict) or set(spec) - {'members', 'role'}:
            errors.append('departments.%s must be a number of members or {"members": n, "role": "..."}' % name)
            continue
        count, role = spec.get('members', 1), spec.get('role', '')
        if not isinstance(count, int) or isinstance(count, bool) or not 0 <= count <= MAX_DEPARTMENT_MEMBERS:
            errors.append('departments.%s.members must be 0 to %d' % (name, MAX_DEPARTMENT_MEMBERS))
            continue
        if not isinstance(role, str) or len(role) > 2000:
            errors.append('departments.%s.role must be text of at most 2,000 characters' % name)
            continue
        if count:
            clean[name] = {'members': count, 'role': role}
    return clean, errors


def parse_departments(text: str | None, base: dict | None = None) -> dict | None:
    """Run option --departments: None or '' -> None (the harness decides); 'none' -> {}; 'finance', 'audit',
    'finance,audit', 'finance=2,audit=1' -> those departments, keeping role texts the harness gives them."""
    if text is None or not str(text).strip():
        return None
    value = str(text).strip().lower()
    if value in ('none', 'work', 'off'):
        return {}
    result = {}
    for part in value.replace('+', ',').split(','):
        name, _, count = part.strip().partition('=')
        if not name:
            continue
        number = int(count) if count.strip() else 1
        cleaned, errors = clean_departments({name: number})
        if errors:
            raise ValueError(errors[0])
        if cleaned:
            result[name] = dict(cleaned[name], role=((base or {}).get(name) or {}).get('role', ''))
    return result


def default_pipeline() -> dict:
    return {'members': 1, 'roles': [], 'max_continues': 0, 'continue_prompt': '', 'max_turns': None,
            'departments': {}}


def tools_errors(folder: str | Path) -> list[str]:
    files = [p for p in Path(folder).rglob('*') if p.is_file()] if Path(folder).is_dir() else []
    total = sum(p.stat().st_size for p in files)
    errors = []
    if len(files) > TOOLS_MAX_FILES:
        errors.append('tools/ has %d files (limit %d)' % (len(files), TOOLS_MAX_FILES))
    if total > TOOLS_MAX_BYTES:
        errors.append('tools/ has %d bytes (limit %d)' % (total, TOOLS_MAX_BYTES))
    return errors


def read_folder(folder: str | Path) -> dict:
    """A materialized harness folder as the agent uses it. rules.json problems are reported apart from `errors`: a
    rule the checker cannot use is dropped, it does not invalidate the version."""
    from orgbench_preview import rules as rules_mod
    folder = Path(folder)
    member_md = (folder / 'member.md').read_text(encoding='utf-8') if (folder / 'member.md').exists() else ''
    text = (folder / 'pipeline.json').read_text(encoding='utf-8') if (folder / 'pipeline.json').exists() else ''
    pipeline, errors = load_pipeline(text)
    errors += tools_errors(folder / 'tools')
    tools = sorted(p.relative_to(folder / 'tools').as_posix() for p in (folder / 'tools').rglob('*')
                   if p.is_file()) if (folder / 'tools').is_dir() else []
    rules, rule_errors = rules_mod.load_folder(folder)
    book = folder / 'rules.json'
    roles, role_errors = rules_mod.load_roles(book.read_text(encoding='utf-8') if book.exists() else '')
    return {'member_md': member_md, 'pipeline': pipeline, 'errors': errors, 'tools': tools,
            'tools_dir': folder / 'tools', 'rules': rules, 'rule_errors': rule_errors + role_errors, 'roles': roles}


def join_rulebooks(books: list[dict]) -> dict:
    """One rules.json from several: their rules one after the other. Two rules with one id, or roles in more than one
    book, are an error: which of them should hold?"""
    rules = [rule for book in books for rule in book.get('rules') or []]
    ids = [rule.get('id') for rule in rules]
    twice = sorted({str(i) for i in ids if ids.count(i) > 1})
    if twice:
        raise ValueError('rule books share the rule ids %s' % ', '.join(twice))
    roles = [book['roles'] for book in books if book.get('roles')]
    if len(roles) > 1:
        raise ValueError('more than one of the rule books gives roles')
    return {'about': ' | '.join(str(book.get('about') or '') for book in books), **({'roles': roles[0]} if roles else {}),
            'rules': rules}


def install_rulebook(repo: str | Path, book: str | Path) -> str:
    """Put a rule book (a folder with rules.json and optionally tools/) into the harness and commit; returns the new
    head. `book` is a folder, the name of one under rulebooks/, or several of them joined with + (join_rulebooks)."""
    repo, sources, tools = Path(repo), [], set()
    for name in [str(book)] if Path(book).is_dir() else str(book).split('+'):
        source = Path(name) if Path(name).is_dir() else ROOT / 'rulebooks' / name
        if not (source / 'rules.json').exists():
            raise FileNotFoundError('rule book %s has no rules.json' % name)
        sources.append(source)
        mine = {p.relative_to(source).as_posix() for p in (source / 'tools').rglob('*') if p.is_file()}
        if tools & mine:
            raise ValueError('rule books share the files %s' % ', '.join(sorted(tools & mine)))
        tools |= mine
    if len(sources) == 1:
        shutil.copy(sources[0] / 'rules.json', repo / 'rules.json')
    else:
        joined = join_rulebooks([json.loads((s / 'rules.json').read_text(encoding='utf-8')) for s in sources])
        (repo / 'rules.json').write_text(json.dumps(joined, indent=1, ensure_ascii=False) + '\n', encoding='utf-8', newline='\n')
    for source in sources:
        if (source / 'tools').is_dir():
            shutil.copytree(source / 'tools', repo / 'tools', dirs_exist_ok=True)
    git(repo, 'add', '-A')
    git(repo, 'commit', '-q', '-m', 'H0 + rule book %s' % '+'.join(s.name for s in sources))
    return head(repo)


def materialize(repo: str | Path, rev: str, target: str | Path) -> Path:
    """Write revision REV of the harness repository into TARGET (a plain folder, no .git), for one attempt."""
    target = Path(target)
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    data = subprocess.run(['git', '-C', str(repo), 'archive', '--format=tar', rev], capture_output=True,
                          check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        archive.extractall(target, filter='data')
    return target


def stats(repo: str | Path, rev: str = 'HEAD', against: str | None = None) -> dict:
    """Size and change counts of a harness version (for reports: does the harness keep growing?)."""
    def show(path, at):
        try:
            return git(repo, 'show', '%s:%s' % (at, path))
        except subprocess.CalledProcessError:
            return ''
    from orgbench_preview import rules as rules_mod
    member_md, notes = show('member.md', rev), show('NOTES.md', rev)
    pipeline, errors = load_pipeline(show('pipeline.json', rev) or '{}')
    rules, rule_errors = rules_mod.load(show('rules.json', rev))
    tools = [p for p in git(repo, 'ls-tree', '-r', '--name-only', rev).split('\n') if p.startswith('tools/')]
    result = {'rev': git(repo, 'rev-parse', '--short', rev).strip(), 'member_md_chars': len(member_md),
              'member_md_lines': member_md.count('\n'),
              'member_md_rule_lines': sum(1 for line in member_md.split('\n') if RULE_LINE.match(line)),
              'notes_lines': notes.count('\n'),
              'notes_rule_lines': sum(1 for line in notes.split('\n') if RULE_LINE.match(line)),
              'tools_files': len(tools), 'pipeline': pipeline, 'pipeline_errors': errors,
              'rules': rules_mod.counts(rules), 'rule_errors': rule_errors}
    if against:
        changes = {}
        for line in git(repo, 'diff', '--numstat', against, rev).strip().split('\n'):
            if line:
                added, deleted, path = line.split('\t')
                changes[path] = {'added': int(added) if added != '-' else None,
                                 'deleted': int(deleted) if deleted != '-' else None}
        result['changes_since'] = git(repo, 'rev-parse', '--short', against).strip()
        result['changes'] = changes
    return result


def env_path(path: str | Path) -> str:
    return Path(path).as_posix() if os.name == 'nt' else str(path)
