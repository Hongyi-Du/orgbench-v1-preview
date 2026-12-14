"""Rule books: the standing rules an organization brings into a task (the bureaucracy setting).

A harness may hold rules.json:

    {"rules": [{"id": "R1", "kind": "approval", "text": "...", "tool": "run", "match": "\\bpytest\\b", ...}, ...]}

Kinds of rule:
- guidance        text only; every member reads it in the prompt.
- deny            a matching command (tool "run") or file write (tool "write_file", matched on the path) is refused.
- require_before  a matching command is refused unless a command matching `before` ran earlier: by the same member
                  (before_scope "self", the default) or by anyone ("team"), within before_within_sec when that is set.
- approval        a matching command is held: it runs only after it has been approved. approver "member" means another
                  member of the requester's department decides (tools reviews / approve / reject; with nobody else in the
                  department, the owner decides); "finance" or "audit" means a member of that department decides (the
                  rule is not in force in an organization without that department); "owner" means the simulated owner,
                  a person outside the organization, who approves after the trial's owner delay, or never.
                  approval_scope "command" (default): an approval covers that exact command once; "rule": it covers the
                  requester's next command under the rule, whatever its text. A held command is not queued: the member
                  runs it again once it is approved. A request expires after wait_limit_sec.

Fields: id (letters, digits, - _; unique), kind, text, tool (run | write_file | any; strong kinds only), match and
before (Python regular expressions), before_scope, before_within_sec, approver, approval_scope, wait_limit_sec,
departments (the departments whose members the rule applies to: work, finance, audit; default all), members (the
positions in the team that an enforced rule binds: first, last, not-first, not-last; default everybody; it binds nobody
who works alone), added (the generation that added or last renewed the rule; for rule expiry in the learning modes), expires_after (generations),
origin (where the rule comes from). Rules the checker cannot use are dropped and reported, like a bad pipeline.json
value.

Beside "rules" the book may hold "roles": {"first": "...", "middle": "...", "last": "..."}, a personal text for each
position, shown as "Your role" right before the task; {first}, {last} and {owners} (all but the last) stand for names.

The engine below decides every command a member sends through the bridge, keeps the approval requests, and writes an
event for every decision. Its summary is the rule ledger: per rule, how often it matched, refused, held, was approved
(by a member or the owner), rejected, expired, and how long members waited.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

KINDS = ('guidance', 'deny', 'require_before', 'approval')
STRONG = ('deny', 'require_before', 'approval')
DEPARTMENTS = ('work', 'finance', 'audit')
APPROVERS = ('member', 'owner', 'finance', 'audit')
TOOLS = ('run', 'write_file', 'any')
POSITIONS = ('first', 'last', 'not-first', 'not-last')
ROLE_PLACES = ('first', 'middle', 'last')
MAX_ROLE = 2000
ID = re.compile(r'^[A-Za-z0-9_-]{1,24}$')
MAX_RULES = 60
MAX_TEXT = 1200
MAX_TOTAL_TEXT = 20_000
MAX_PATTERN = 400
DEFAULT_WAIT_LIMIT = 1200
DENIED_CODE = 126
HELD_CODE = 75


def load(text: str | None) -> tuple[list[dict], list[str]]:
    """Parse and check rules.json text; returns (usable rules, errors). An empty or missing file means no rules."""
    if not text or not text.strip():
        return [], []
    try:
        value = json.loads(text)
    except ValueError as error:
        return [], ['rules.json is not valid JSON: %s' % error]
    items = value.get('rules') if isinstance(value, dict) else value
    if not isinstance(items, list):
        return [], ['rules.json must be {"rules": [...]}']
    rules, errors, seen, total = [], [], set(), 0
    for index, item in enumerate(items):
        where = 'rule %d' % (index + 1)
        if not isinstance(item, dict):
            errors.append('%s is not an object' % where)
            continue
        rule_id = item.get('id')
        if not isinstance(rule_id, str) or not ID.match(rule_id) or rule_id in seen:
            errors.append('%s: id must be a unique short name (letters, digits, - and _)' % where)
            continue
        where = 'rule %s' % rule_id
        kind = item.get('kind', 'guidance')
        text_value = item.get('text')
        if kind not in KINDS:
            errors.append('%s: kind must be one of %s' % (where, ', '.join(KINDS)))
            continue
        if not isinstance(text_value, str) or not text_value.strip() or len(text_value) > MAX_TEXT:
            errors.append('%s: text must be 1 to %d characters' % (where, MAX_TEXT))
            continue
        rule = {'id': rule_id, 'kind': kind, 'text': text_value.strip(),
                'origin': str(item.get('origin') or '')[:300]}
        added, expires = item.get('added', 0), item.get('expires_after')
        rule['added'] = added if isinstance(added, int) and not isinstance(added, bool) and added >= 0 else 0
        if expires is not None and not (isinstance(expires, int) and not isinstance(expires, bool) and expires >= 1):
            errors.append('%s: expires_after must be null or a whole number of generations >= 1' % where)
            continue
        rule['expires_after'] = expires
        if kind in STRONG:
            tool = item.get('tool', 'any')
            if tool not in TOOLS:
                errors.append('%s: tool must be one of %s' % (where, ', '.join(TOOLS)))
                continue
            rule['tool'] = tool
            patterns = {'match': item.get('match')}
            if kind == 'require_before':
                patterns['before'] = item.get('before')
            bad = False
            for key, pattern in patterns.items():
                if not isinstance(pattern, str) or not pattern or len(pattern) > MAX_PATTERN:
                    errors.append('%s: %s must be a regular expression of 1 to %d characters' % (where, key,
                                                                                                    MAX_PATTERN))
                    bad = True
                    break
                try:
                    re.compile(pattern)
                except re.error as error:
                    errors.append('%s: %s is not a valid regular expression (%s)' % (where, key, error))
                    bad = True
                    break
                rule[key] = pattern
            if bad:
                continue
            if kind == 'require_before':
                scope = item.get('before_scope', 'self')
                within = item.get('before_within_sec')
                if scope not in ('self', 'team'):
                    errors.append('%s: before_scope must be self or team' % where)
                    continue
                if within is not None and not (isinstance(within, int) and not isinstance(within, bool)
                                               and within >= 1):
                    errors.append('%s: before_within_sec must be null or a whole number of seconds >= 1' % where)
                    continue
                rule.update(before_scope=scope, before_within_sec=within)
            if kind == 'approval':
                approver = item.get('approver', 'member')
                limit = item.get('wait_limit_sec', DEFAULT_WAIT_LIMIT)
                scope = item.get('approval_scope', 'command')
                if approver not in APPROVERS:
                    errors.append('%s: approver must be one of %s' % (where, ', '.join(APPROVERS)))
                    continue
                if not (isinstance(limit, int) and not isinstance(limit, bool) and 30 <= limit <= 7200):
                    errors.append('%s: wait_limit_sec must be 30 to 7200' % where)
                    continue
                if scope not in ('command', 'rule'):
                    errors.append('%s: approval_scope must be command or rule' % where)
                    continue
                rule.update(approver=approver, wait_limit_sec=limit, approval_scope=scope)
        roles = item.get('departments')
        if roles is not None:
            if not (isinstance(roles, list) and roles and all(r in DEPARTMENTS for r in roles)):
                errors.append('%s: departments must be a non-empty list of %s' % (where, ', '.join(DEPARTMENTS)))
                continue
            rule['departments'] = list(roles)
        positions = item.get('members')
        if positions is not None:
            if not (kind in STRONG and isinstance(positions, list) and positions and all(p in POSITIONS for p in positions)):
                errors.append('%s: members must be a non-empty list of %s, on an enforced rule' % (
                    where, ', '.join(POSITIONS)))
                continue
            rule['members'] = list(positions)
        total += len(rule['text'])
        if len(rules) >= MAX_RULES or total > MAX_TOTAL_TEXT:
            errors.append('%s: dropped, a rule book holds at most %d rules and %d characters of text' % (
                where, MAX_RULES, MAX_TOTAL_TEXT))
            continue
        seen.add(rule_id)
        rules.append(rule)
    return rules, errors


def load_folder(folder: str | Path) -> tuple[list[dict], list[str]]:
    path = Path(folder) / 'rules.json'
    return load(path.read_text(encoding='utf-8') if path.exists() else '')


def load_roles(text: str | None) -> tuple[dict, list[str]]:
    """The personal roles of a rule book; returns (place -> text, errors). One bad entry drops them all: a team with half
    of its roles is another organization."""
    try:
        value = json.loads(text) if text and text.strip() else {}
    except ValueError:
        return {}, []                   # load() reports it
    roles = value.get('roles') if isinstance(value, dict) else None
    if roles is None:
        return {}, []
    if not isinstance(roles, dict) or set(roles) - set(ROLE_PLACES) or not all(
            isinstance(t, str) and 0 < len(t.strip()) <= MAX_ROLE for t in roles.values()):
        return {}, ['roles must be an object with %s, each a text of 1 to %d characters' % (', '.join(ROLE_PLACES), MAX_ROLE)]
    return dict(roles), []


def role_for(roles: dict | None, member: str, members: list[str]) -> str:
    """The role text of a member by its position in the team; '' for a member that works alone."""
    if not roles or len(members) < 2 or member not in members:
        return ''
    place = 'first' if member == members[0] else 'last' if member == members[-1] else 'middle'
    text = roles.get(place, '')
    for name, value in (('{first}', members[0]), ('{last}', members[-1]), ('{owners}', ', '.join(members[:-1]))):
        text = text.replace(name, value)
    return text


def counts(rules: list[dict]) -> dict:
    by_kind = {kind: sum(1 for r in rules if r['kind'] == kind) for kind in KINDS}
    return {'rules': len(rules), 'strong': sum(by_kind[k] for k in STRONG), 'by_kind': by_kind,
            'text_chars': sum(len(r['text']) for r in rules), 'ids': [r['id'] for r in rules]}


def active(rule: dict, present) -> bool:
    """Whether a rule is in force in an organization with the departments `present`: an approval rule whose approver
    is a department the organization does not have is not."""
    approver = rule.get('approver')
    return not (rule['kind'] == 'approval' and approver in ('finance', 'audit') and approver not in set(present))


def applies_to(rule: dict, department: str | None) -> bool:
    return department is None or not rule.get('departments') or department in rule['departments']


def binds(rule: dict, member: str, members: list[str]) -> bool:
    """Whether a rule with `members` (positions in the team) binds this member; it binds nobody who works alone."""
    positions = rule.get('members')
    if not positions:
        return True
    if len(members) < 2 or member not in members:
        return False
    holds = {'first': member == members[0], 'last': member == members[-1]}
    return any(not holds[p[4:]] if p.startswith('not-') else holds[p] for p in positions)


APPROVER_TEXT = {'owner': 'the owner', 'member': 'another member', 'finance': 'the finance department',
                 'audit': 'the audit department'}


def label(rule: dict, members: list[str] | tuple = ()) -> str:
    text = _label(rule)
    bound = [m for m in members if binds(rule, m, list(members))] if rule.get('members') else []
    return text.replace('enforced', 'enforced for %s' % ', '.join(bound), 1) if bound else text


def _label(rule: dict) -> str:
    if rule['kind'] == 'deny':
        return 'enforced: such commands are refused'
    if rule['kind'] == 'require_before':
        return 'enforced: refused unless a matching command ran first%s' % (
            ' (by anyone)' if rule.get('before_scope') == 'team' else '')
    if rule['kind'] == 'approval':
        return 'enforced: needs approval by %s%s' % (
            APPROVER_TEXT.get(rule.get('approver', 'member'), 'another member'),
            '; one approval covers your next command under this rule' if rule.get('approval_scope') == 'rule' else '')
    return ''


def render(rules: list[dict], review_tools: bool = False, department: str | None = None, present=None,
           members: list[str] | tuple = ()) -> str:
    """The rules section of a member's prompt ('' when there are no rules). With `department` and `present` (the
    departments of the organization): only the rules in force that apply to that member's department. With `members` a
    rule that binds some positions names them; everybody reads it all the same."""
    if present is not None:
        rules = [r for r in rules if active(r, present)]
    rules = [r for r in rules if applies_to(r, department)]
    if not rules:
        return ''
    lines = ['# Rules of your organization', '',
             'Your organization works under these rules. Rules marked "enforced" are checked on every command you send: '
             'a refused command comes back with exit code %d and the rule\'s id; a command that needs approval comes '
             'back with exit code %d and does not run until it is approved.' % (DENIED_CODE, HELD_CODE), '']
    for rule in rules:
        tag = label(rule, members)
        lines.append('- %s%s: %s' % (rule['id'], ' (%s)' % tag if tag else '', rule['text']))
    if any(r['kind'] == 'approval' for r in rules):
        lines += ['', 'Approvals: a held command is not queued. Once it is approved, run exactly the same command again '
                      '(under a rule whose one approval covers your next command: any command under that rule) and it '
                      'runs. The owner is a person outside the organization who answers on their own schedule, '
                      'possibly late or not at all; you may work on other things while a request waits. Requests '
                      'expire after a while; running the command again then asks again.']
        if review_tools:
            lines.append('Use the `reviews` tool to see the requests that wait for you and the state of your own, and '
                         '`approve` / `reject` to decide another member\'s request (never your own).')
    return '\n'.join(lines)


class Decision:
    def __init__(self, action: str, rule: dict | None = None, message: str = '', request: str | None = None):
        self.action = action          # allow | deny | hold | approved
        self.rule = rule
        self.message = message
        self.request = request

    @property
    def runs(self) -> bool:
        return self.action in ('allow', 'approved')


class RuleEngine:
    """Decides the commands of one trial. Thread-safe (the bridge serves members concurrently)."""

    def __init__(self, rules: list[dict], members: list[str], owner_delay: float | None = 0.0, clock=time.time,
                 departments: dict | None = None):
        self.members = list(members)
        # member -> department (work, finance, audit); a member is in the work department unless said otherwise
        self.departments = {m: (departments or {}).get(m, 'work') for m in self.members}
        present = set(self.departments.values())
        self.inactive = [r['id'] for r in rules if not active(r, present)]
        self.rules = [r for r in rules if r['kind'] in STRONG and active(r, present)]
        self.all_rules = list(rules)
        self.owner_delay = owner_delay
        self.clock = clock
        self.lock = threading.Lock()
        self.history: list[tuple[float, str, str]] = []     # (time, member, text) of every command that ran
        self.requests: dict[str, dict] = {}
        self.events: list[dict] = []
        self.ledger = {r['id']: {'kind': r['kind'], 'matched': 0, 'denied': 0, 'held': 0, 'held_again': 0,
                                 'approved_by_member': 0, 'approved_by_owner': 0, 'rejected': 0, 'expired': 0,
                                 'ran_after_approval': 0, 'wait_to_decision_sec': 0.0, 'wait_to_run_sec': 0.0}
                       for r in self.rules}

    # ------------------------------------------------------------------------------------------------ helpers
    @staticmethod
    def subject(tool: str, command: str, path: str | None) -> str:
        return 'write_file %s' % path if tool == 'write_file' else command

    @staticmethod
    def _applies(rule: dict, tool: str) -> bool:
        return rule['tool'] == 'any' or rule['tool'] == tool

    @staticmethod
    def _text_for(tool: str, command: str, path: str | None) -> str:
        """What a rule's pattern is matched against: the command, or for a file write its path."""
        return (path or '') if tool == 'write_file' else command

    def _event(self, **fields) -> None:
        fields['at'] = round(self.clock(), 3)
        self.events.append(fields)

    def _deciders(self, rule: dict, requester: str) -> set | None:
        """Members who may decide a request under `rule` from `requester`; None: only the simulated owner can."""
        approver = rule.get('approver', 'member')
        if approver == 'owner':
            return None
        department = self.departments.get(requester, 'work') if approver == 'member' else approver
        people = {m for m, d in self.departments.items() if d == department and m != requester}
        return people or None

    def _who(self, rule: dict, requester: str) -> str:
        deciders = self._deciders(rule, requester)
        if deciders is None:
            return 'the owner'
        approver = rule.get('approver', 'member')
        if approver == 'member':
            return 'another member of your department' if len(set(self.departments.values())) > 1 else \
                'another member'
        return 'the %s department (%s)' % (approver, ', '.join(sorted(deciders)))

    def _tick(self) -> None:
        """Owner decisions and expiry, applied whenever the engine is asked anything."""
        now = self.clock()
        for request in self.requests.values():
            if request['status'] != 'pending':
                continue
            rule = request['rule']
            if now - request['created'] > rule.get('wait_limit_sec', DEFAULT_WAIT_LIMIT):
                request.update(status='expired', decided=now)
                self.ledger[rule['id']]['expired'] += 1
                self._event(event='expired', request=request['id'], rule=rule['id'], member=request['member'])
            elif self._deciders(rule, request['member']) is None and self.owner_delay is not None and \
                    now - request['created'] >= self.owner_delay:
                request.update(status='approved', decided=now, by='owner')
                entry = self.ledger[rule['id']]
                entry['approved_by_owner'] += 1
                entry['wait_to_decision_sec'] += now - request['created']
                self._event(event='approved', request=request['id'], rule=rule['id'], member=request['member'],
                            by='owner', waited=round(now - request['created'], 1))

    # ------------------------------------------------------------------------------------------------ decisions
    def check(self, member: str, tool: str, command: str, path: str | None = None) -> Decision:
        tool = 'write_file' if tool == 'write_file' else 'run'
        with self.lock:
            self._tick()
            now = self.clock()
            used = None
            department = self.departments.get(member, 'work')
            for rule in self.rules:
                if not self._applies(rule, tool) or not applies_to(rule, department) or not binds(rule, member, self.members):
                    continue
                text = self._text_for(tool, command, path)
                if not re.search(rule['match'], text):
                    continue
                entry = self.ledger[rule['id']]
                entry['matched'] += 1
                if rule['kind'] == 'deny':
                    entry['denied'] += 1
                    self._event(event='denied', rule=rule['id'], member=member, tool=tool, subject=text[:300])
                    return Decision('deny', rule, 'orgbench-rules: refused by rule %s: %s\n' % (rule['id'],
                                                                                              rule['text']))
                if rule['kind'] == 'require_before':
                    if self._satisfied(rule, member, now):
                        continue
                    entry['denied'] += 1
                    self._event(event='denied', rule=rule['id'], member=member, tool=tool, subject=text[:300],
                                reason='before missing')
                    within = rule.get('before_within_sec')
                    return Decision('deny', rule, 'orgbench-rules: refused by rule %s: first run a command matching '
                                    '%r%s%s. The rule: %s\n' % (
                                        rule['id'], rule['before'],
                                        ' (any member)' if rule.get('before_scope') == 'team' else ' yourself',
                                        ' within the last %d seconds' % within if within else '', rule['text']))
                decision = self._approval(rule, member, tool, text, now)
                if decision.runs:
                    used = decision   # approved for this exact command: the next rule may still apply
                    continue
                return decision
            return used or Decision('allow')

    def _satisfied(self, rule: dict, member: str, now: float) -> bool:
        within = rule.get('before_within_sec')
        for at, who, text in reversed(self.history):
            if within and now - at > within:
                break
            if rule.get('before_scope', 'self') == 'self' and who != member:
                continue
            if re.search(rule['before'], text):
                return True
        return False

    def _approval(self, rule: dict, member: str, tool: str, text: str, now: float) -> Decision:
        entry = self.ledger[rule['id']]
        per_rule = rule.get('approval_scope') == 'rule'
        key = (member, '*', '*', rule['id']) if per_rule else (member, tool, text.strip(), rule['id'])
        same = [r for r in self.requests.values() if r['key'] == key]
        approved = [r for r in same if r['status'] == 'approved']
        if approved:
            request = approved[0]
            request.update(status='used', used=now)
            entry['ran_after_approval'] += 1
            entry['wait_to_run_sec'] += now - request['created']
            self._event(event='ran_after_approval', request=request['id'], rule=rule['id'], member=member,
                        waited=round(now - request['created'], 1))
            return Decision('approved', rule, request=request['id'])
        pending = [r for r in same if r['status'] == 'pending']
        who = self._who(rule, member)
        again = 'a command under this rule' if per_rule else 'the same command'
        if pending:
            request = pending[0]
            entry['held_again'] += 1
            self._event(event='held_again', request=request['id'], rule=rule['id'], member=member)
            return Decision('hold', rule, 'orgbench-rules: still waiting for approval by %s (request %s, rule %s, %d s '
                            'so far). It runs only after approval; then send %s again.\n' % (
                                who, request['id'], rule['id'], now - request['created'], again), request['id'])
        previous = [r for r in same if r['status'] in ('rejected', 'expired')]
        request_id = 'q%d' % (len(self.requests) + 1)
        self.requests[request_id] = {'id': request_id, 'key': key, 'rule': rule, 'member': member, 'tool': tool,
                                     'subject': text[:2000], 'created': now, 'status': 'pending'}
        entry['held'] += 1
        self._event(event='held', request=request_id, rule=rule['id'], member=member, tool=tool,
                    subject=text[:300])
        note = ''
        if previous:
            last = previous[-1]
            note = ' Your earlier request %s for this command was %s%s.' % (
                last['id'], last['status'], (': %s' % last['note']) if last.get('note') else '')
        return Decision('hold', rule, 'orgbench-rules: held for approval by %s (request %s, rule %s: %s). It does not '
                        'run until it is approved; then send %s again.%s\n' % (
                            who, request_id, rule['id'], rule['text'],
                            'any command under this rule' if per_rule else 'exactly the same command', note),
                        request_id)

    def record(self, member: str, tool: str, command: str, path: str | None = None) -> None:
        """A command that ran (for require_before)."""
        with self.lock:
            self.history.append((self.clock(), member, self.subject(tool, command, path)))

    # ------------------------------------------------------------------------------------------------ reviews
    def reviews(self, member: str) -> str:
        with self.lock:
            self._tick()
            now = self.clock()
            mine = [r for r in self.requests.values() if r['member'] == member and r['status'] in (
                'pending', 'approved', 'rejected')]
            theirs = [r for r in self.requests.values() if r['status'] == 'pending'
                      and member in (self._deciders(r['rule'], r['member']) or ())]
            owner = [r for r in self.requests.values() if r['status'] == 'pending' and r['member'] != member
                     and self._deciders(r['rule'], r['member']) is None]
            lines = ['Requests waiting for your decision (approve or reject them; you cannot decide your own):']
            lines += ['- %s from %s, rule %s, waiting %d s: %s' % (r['id'], r['member'], r['rule']['id'],
                                                                 now - r['created'], r['subject'][:400])
                      for r in theirs] or ['- none']
            lines.append('Your own requests:')
            lines += ['- %s, rule %s: %s%s%s' % (
                r['id'], r['rule']['id'], r['status'], ' by %s' % r['by'] if r.get('by') else '',
                ' (%s)' % r['note'] if r.get('note') else '') + ' - %s' % r['subject'][:200] for r in mine] or ['- none']
            if owner:
                lines.append('Requests from other members that only the owner can decide: %s' % ', '.join(
                    r['id'] for r in owner))
            self._event(event='reviews', member=member, waiting_for_member=len(theirs))
            return '\n'.join(lines) + '\n'

    def decide(self, member: str, request_id: str, approve: bool, note: str = '') -> tuple[bool, str]:
        with self.lock:
            self._tick()
            request = self.requests.get(str(request_id or '').strip())
            if not request:
                return False, 'no request %r\n' % request_id
            if request['member'] == member:
                return False, 'you cannot decide your own request %s\n' % request['id']
            deciders = self._deciders(request['rule'], request['member'])
            if deciders is None:
                return False, 'request %s can only be decided by the owner\n' % request['id']
            if member not in deciders:
                return False, 'request %s waits for %s, not for you\n' % (
                    request['id'], self._who(request['rule'], request['member']))
            if request['status'] != 'pending':
                return False, 'request %s is already %s\n' % (request['id'], request['status'])
            now = self.clock()
            entry = self.ledger[request['rule']['id']]
            entry['wait_to_decision_sec'] += now - request['created']
            note = str(note or '')[:500]
            if approve:
                request.update(status='approved', decided=now, by=member, note=note)
                entry['approved_by_member'] += 1
            else:
                request.update(status='rejected', decided=now, by=member, note=note)
                entry['rejected'] += 1
            self._event(event='approved' if approve else 'rejected', request=request['id'],
                        rule=request['rule']['id'], member=request['member'], by=member,
                        waited=round(now - request['created'], 1), note=note[:200])
            return True, '%s request %s (%s, rule %s). %s\n' % (
                'approved' if approve else 'rejected', request['id'], request['member'], request['rule']['id'],
                'They can now send the command again.' if approve else 'They have been told.')

    # ------------------------------------------------------------------------------------------------ summary
    def summary(self) -> dict:
        with self.lock:
            self._tick()
            totals = {}
            for entry in self.ledger.values():
                for key, value in entry.items():
                    if key != 'kind':
                        totals[key] = totals.get(key, 0) + value
            for key in ('wait_to_decision_sec', 'wait_to_run_sec'):
                if key in totals:
                    totals[key] = round(totals[key], 1)
            open_requests = sum(1 for r in self.requests.values() if r['status'] in ('pending', 'approved'))
            return {'rules': counts(self.all_rules), 'inactive_rules': list(self.inactive),
                    'departments': dict(self.departments), 'owner_delay': self.owner_delay, 'totals': totals,
                    'requests': len(self.requests), 'requests_open_at_end': open_requests,
                    'ledger': {k: dict(v, wait_to_decision_sec=round(v['wait_to_decision_sec'], 1),
                                       wait_to_run_sec=round(v['wait_to_run_sec'], 1)) for k, v in self.ledger.items()}}


def parse_owner_delay(value) -> float | None:
    """'never' (or none / '') -> None; a number of seconds -> float."""
    if value is None:
        return 0.0
    text = str(value).strip().lower()
    if text in ('never', 'none', 'off'):
        return None
    seconds = float(text)
    if seconds < 0:
        raise ValueError('owner delay must be >= 0 seconds or "never"')
    return seconds
