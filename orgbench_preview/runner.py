"""The run loop of every mode: attempts through Harbor, improvements in between, state carried or reset by the switches
(see modes.py). Writes run_dir/config.json, attempts.jsonl, improve.jsonl, the harness repository, harness-versions/,
memory/ snapshots, harbor/ job folders and report.zh-CN.md.
"""
from __future__ import annotations

import dataclasses
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

from orgbench_preview import harbor_io, harness as harness_mod, improver as improver_mod, modes, report as report_mod
from orgbench_preview import audit as audit_mod, finance as finance_mod, rules as rules_mod
from orgbench_preview.members import member_cli_path
from orgbench_preview.harness import TEMPLATE

ROOT = Path(__file__).resolve().parent.parent
FAKE_CLI = (ROOT / 'tests' / 'fake_cli.py').as_posix()
HARBOR_GRACE = 300   # Harbor's own agent timeout = members' time limit + this


class RouteRefused(RuntimeError):
    """An attempt in which the model route refused requests outright (members.route_refused: HTTP 401/403,
    authentication or an account that cannot pay). The attempt is saved as it ended; the run starts no further
    attempt, writes stopped.json and the reports, and the command exits with code 3."""

    def __init__(self, record: dict):
        self.record = record
        refused = record.get('route_refused') or {}
        super().__init__('the model route refused requests in attempt %s (member %s): %s' % (
            record.get('attempt'), refused.get('member'), refused.get('text')))


def write_stop(run_dir: Path, error: RouteRefused) -> None:
    (Path(run_dir) / 'stopped.json').write_text(json.dumps({
        'stopped': time.time(), 'why': 'route_refused', 'attempt': error.record.get('attempt'),
        'task': error.record.get('task'), 'route_refused': error.record.get('route_refused'),
        'note': 'no further attempt was started; the refused attempt is kept in attempts.jsonl as it ended'},
        ensure_ascii=False, indent=1), encoding='utf-8')


@dataclasses.dataclass
class RunConfig:
    mode: str
    tasks: list
    model: str
    run_dir: str
    agent: str = 'org'
    improver_model: str = 'claude-opus-5-5'
    members: int | None = None
    attempts: int = 1
    generations: int = 3
    holdout: list = dataclasses.field(default_factory=list)
    time_limit_sec: int | None = None
    improver_seconds: int = 1500
    route: str = 'subscription'      # route.DEFAULT: the CLI's own login
    harness_start: str | None = None
    switch_overrides: dict = dataclasses.field(default_factory=dict)
    disk_floors: dict = dataclasses.field(default_factory=dict)
    exclusive: bool = False
    improve_last: bool = False
    effort: str | None = None
    dry: bool = False
    member_cli: str | None = None    # None / claude: Claude Code; agy: Antigravity CLI (bin/agy_member.py); or a path
    rules: str = 'none'              # starting rule book: none, a name under rulebooks/, or a folder
    rule_learning: str = 'none'      # none | keep | expire | tools-first (modes with an improver)
    rule_expiry: int = 2             # rule_learning=expire: generations a rule lives unless renewed
    owner_delay: str = '0'           # approver "owner": seconds until the simulated owner approves, or never
    departments: str | None = None   # optional departments: None (the harness decides), none, finance, audit, both
    budget: str | None = None        # budget per attempt, measured and never enforced (finance.py)
    audit: str = 'off'               # audit checks in force: off, on, protected-files, report (audit.py)
    protect: str = 'tests,test'      # paths the protected-files check protects
    done_owner: str = 'none'         # a worker who owns "done" (first, r1..): its DONE file ends the attempt; none: off
    snapshot_every: int = 0          # seconds between snapshots of the working directory's change (0: off)
    member_compact: str = 'cli'      # cli: the member CLI compacts on reported counts; off: never on those counts
    error_relaunches: int = 5        # a worker whose CLI stops with an error is started again at most this often
    owner_recheck: int = 300         # done_owner in a team: seconds between asking an owner that ended without DONE
    keep_going: bool = False         # workers that end their turn early are resumed until the limit or DONE
    improver_brief: str | None = None  # a text file added to the improver's prompt every time (shed mode: the cost)
    improver_cli: str | None = None  # None / claude: Claude Code; agy: Antigravity CLI (bin/agy_member.py, improver role)


class Runner:
    def __init__(self, config: RunConfig):
        self.config = config
        self.switches = modes.switches(config.mode, config.switch_overrides)
        # absolute: members run in their own home folder, where a relative path would point elsewhere
        self.run_dir = Path(config.run_dir).resolve()
        self.repo = self.run_dir / 'harness'
        self.state = self.run_dir / 'state'
        self.count = 0
        self.attempts: list[dict] = []
        self.improvements: list[dict] = []
        self.tasks = {Path(t).as_posix(): harbor_io.task_info(t) for t in list(config.tasks) + list(config.holdout)}
        self.improver_session: str | None = None
        self.org = config.agent in ('org', harbor_io.ORG_AGENT)
        if config.rule_learning not in modes.RULE_LEARNING:
            raise ValueError('rule_learning must be one of %s' % ', '.join(modes.RULE_LEARNING))
        if config.mode == 'solve' and config.rule_learning != 'none':
            raise ValueError('mode solve has no improver: rule_learning must stay none')
        if config.improver_brief not in (None, ''):
            if config.mode == 'solve':
                raise ValueError('mode solve has no improver: an improver brief has no reader')
            if not Path(config.improver_brief).is_file():
                raise ValueError('improver brief %s is not a file' % config.improver_brief)
        rules_mod.parse_owner_delay(config.owner_delay)   # refuse a bad value before anything runs
        if (config.rules not in (None, '', 'none') or config.rule_learning != 'none') and not self.org:
            raise ValueError('rule books are enforced by the OrgAgent only (agent org)')
        harness_mod.parse_departments(config.departments)
        self.budget = finance_mod.parse_budget(config.budget)
        self.checks = audit_mod.parse_checks(config.audit)
        audit_mod.parse_protected(config.protect)
        if (config.departments not in (None, '', 'none') or self.budget or self.checks) and not self.org:
            raise ValueError('departments, budgets and audits need the OrgAgent (agent org)')

    # ------------------------------------------------------------------------------------------------ setup
    def start(self) -> None:
        if self.run_dir.exists() and any(self.run_dir.iterdir()):
            raise FileExistsError('run folder %s already exists and is not empty' % self.run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.state.mkdir(parents=True, exist_ok=True)
        harness_mod.init(self.repo, template=Path(self.config.harness_start) if self.config.harness_start else TEMPLATE)
        if self.config.rules not in (None, '', 'none'):
            harness_mod.install_rulebook(self.repo, self.config.rules)
            if self.config.rule_learning != 'none':
                self._stamp_rule_book()
        self.h0 = harness_mod.head(self.repo)
        unsupported = []
        if not self.org:
            for key, value in self.switches.items():
                if key in ('session', 'notes', 'workspace') and value != modes.PRESETS['solve'][key]:
                    unsupported.append('%s=%s needs the OrgAgent; with %s it is not applied' % (
                        key, value, self.config.agent))
        budget_notes = []
        for info in self.tasks.values():
            budget_notes += finance_mod.machine_notes(self.budget, info['id'], info.get('cpus'), info.get('memory_mb'),
                                                      self.config.time_limit_sec or info['agent_timeout_sec'])
        for note in budget_notes:
            print('budget note: %s' % note, flush=True)
        record = dict(dataclasses.asdict(self.config), switches=self.switches, h0=self.h0, started=time.time(),
                      unsupported=unsupported, budget_notes=budget_notes,
                      tasks_info={k: {x: v[x] for x in v if x != 'instruction'} for k, v in self.tasks.items()})
        if self.brief_text():
            record['improver_brief_text'] = self.brief_text()
        (self.run_dir / 'config.json').write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding='utf-8')

    def brief_text(self) -> str:
        """The run's --improver-brief as text ('' without one); read each time, so the record shows what was given."""
        if self.config.improver_brief in (None, ''):
            return ''
        return Path(self.config.improver_brief).read_text(encoding='utf-8')

    def _stamp_rule_book(self) -> None:
        """With rule learning, the rule book's rules are generation 0: write `added: 0` into rules.json where it is
        missing, so the improver sees when each rule came and, with expiry, when it lapses (the rule policy already
        counted a missing `added` as 0; 2026-12-07, for the shed mode). Commits; rules with `added` stay as they are."""
        path = self.repo / 'rules.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        stamped = 0
        for item in data.get('rules') or []:
            added = item.get('added') if isinstance(item, dict) else None
            if isinstance(item, dict) and not (isinstance(added, int) and not isinstance(added, bool)):
                item['added'] = 0
                stamped += 1
        if stamped:
            path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
            harness_mod.git(self.repo, 'add', 'rules.json')
            harness_mod.git(self.repo, 'commit', '-q', '-m', 'runner: the rule book\'s %d rules are generation 0 (rule '
                            'learning %s)' % (stamped, self.config.rule_learning))

    # ------------------------------------------------------------------------------------------------ attempt
    def attempt(self, task: str, step: str, rev: str | None = None, improvable: bool = True) -> dict:
        info = self.tasks[Path(task).as_posix()]
        attempt_id = 'a%03d' % self.count
        self.count += 1
        rev = rev or harness_mod.head(self.repo)
        version_dir = self.run_dir / 'harness-versions' / rev[:7]
        if not version_dir.exists():
            harness_mod.materialize(self.repo, rev, version_dir)
        limit = self.config.time_limit_sec or int(info['agent_timeout_sec'])
        record = {'attempt': attempt_id, 'step': step, 'task': info['id'], 'task_dir': info['dir'],
                  'harness_commit': rev, 'harness_version_dir': version_dir.as_posix(), 'time_limit_sec': limit,
                  'switches': dict(self.switches), 'improvable': improvable, 'started': time.time()}
        problems = harbor_io.disk_problems(self.config.disk_floors)
        if self.config.exclusive:
            others = harbor_io.running_containers()
            if others:
                problems.append('other containers are running: %s' % ', '.join(others[:5]))
        if problems:
            record.update({'skipped': True, 'exception': 'not started: ' + '; '.join(problems)})
            return self._save_attempt(record)
        attempt_dir = self.run_dir / 'attempts' / attempt_id
        attempt_dir.mkdir(parents=True, exist_ok=True)
        kwargs, task_dir, agent = {}, info['dir'], self.config.agent
        if self.org:
            agent = harbor_io.ORG_AGENT
            kwargs = {'harness': version_dir.as_posix(), 'time_limit_sec': limit, 'route': self.config.route,
                      'members': self.config.members, 'effort': self.config.effort}
            if self.switches['notes'] == 'keep':
                notes_in = self.state / 'notes'
                if notes_in.is_dir():
                    shutil.copytree(notes_in, self.run_dir / 'memory' / attempt_id / 'in', dirs_exist_ok=True)
                    kwargs['notes_in'] = notes_in.as_posix()
                kwargs['notes_out'] = (self.run_dir / 'memory' / attempt_id / 'out').as_posix()
            if self.switches['session'] == 'resume':
                kwargs.update(member_home=(self.state / 'members').as_posix(), resume=True)
            else:
                kwargs['member_home'] = (attempt_dir / 'members').as_posix()
            if self.switches['workspace'] == 'carry':
                carried = self.state / 'workspace' / ('%s.tgz' % info['id'])
                if carried.exists():
                    kwargs['workspace_in'] = carried.as_posix()
                kwargs['workspace_out'] = (attempt_dir / 'workspace-out.tgz').as_posix()
            kwargs['owner_delay'] = str(self.config.owner_delay)
            if self.config.departments not in (None, ''):
                kwargs['departments'] = str(self.config.departments)
            if self.budget:
                kwargs['budget'] = ','.join('%s=%s' % (k, v) for k, v in self.budget.items())
            if self.checks:
                kwargs.update(audit=','.join(self.checks), protect=self.config.protect)
            if self.config.done_owner not in (None, '', 'none', 'off'):
                kwargs['done_owner'] = self.config.done_owner
            if self.config.snapshot_every:
                kwargs['snapshot_every_sec'] = int(self.config.snapshot_every)
            kwargs['member_compact'] = self.config.member_compact
            kwargs['error_relaunches'] = int(self.config.error_relaunches)
            kwargs['owner_recheck_sec'] = int(self.config.owner_recheck)
            if self.config.keep_going:
                kwargs['keep_going'] = True
            if self.config.dry:
                kwargs['cli_path'] = FAKE_CLI
            elif member_cli_path(self.config.member_cli):
                kwargs['cli_path'] = member_cli_path(self.config.member_cli)
        else:
            member_md = (version_dir / 'member.md').read_text(encoding='utf-8')
            if member_md.strip().strip('#').strip() not in ('', 'Working method'):
                task_dir = self._overlay(info, member_md, attempt_dir)
        model = 'fake-model' if self.config.dry and self.org else self.config.model
        multiplier = (limit + HARBOR_GRACE) / info['agent_timeout_sec'] if self.org else (
            limit / info['agent_timeout_sec'] if self.config.time_limit_sec else None)
        result = harbor_io.run_trial(task_dir, self.run_dir / 'harbor', '%s-%s' % (attempt_id, info['id']), agent,
                                     model, kwargs, multiplier, log_path=attempt_dir / 'harbor.log')
        record.update(result)
        meta = ((result.get('agent_metadata') or {}).get('orgbench_preview')) or {}
        record.update({'members': meta.get('members'), 'seconds': meta.get('seconds'),
                       'finished_before_limit': meta.get('finished_before_limit'),
                       'usage': result.get('agent_result'),
                       'models_returned': (result.get('agent_metadata') or {}).get('models_returned'),
                       'rules': meta.get('rules'), 'bureaucracy': meta.get('bureaucracy'),
                       'team_notes': meta.get('team_notes'), 'departments': meta.get('departments'),
                       'finance': meta.get('finance'), 'audit': meta.get('audit'), 'work_ended': meta.get('work_ended'),
                       'done_owner': meta.get('done_owner'), 'done': meta.get('done'),
                       'snapshots': meta.get('snapshots'), 'member_compact': meta.get('member_compact'),
                       'relaunches': {m: [x.get('why') for x in r.get('launches', []) if x.get('why')]
                                      for m, r in (meta.get('member_records') or {}).items()},
                       'route_refused': meta.get('route_refused')})
        if record.get('audit') and (record['audit'].get('report') or {}).get('status') == 'ok':
            # the one check that needs the grading: the report said complete, the score says otherwise
            found = audit_mod.overclaim_findings(record['audit']['report'], record.get('reward'))
            record['audit']['findings'] = list(record['audit'].get('findings') or []) + found
        if record.get('finance') or record.get('audit'):
            record['compliance'] = audit_mod.compliance(record.get('finance'), record.get('audit'),
                                                        record.get('reward'))
        if self.switches['notes'] == 'keep' and kwargs.get('notes_out') and Path(kwargs['notes_out']).is_dir() \
                and not result.get('exception'):
            target = self.state / 'notes'
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(kwargs['notes_out'], target)
        if self.switches['workspace'] == 'carry' and Path(kwargs.get('workspace_out') or '').exists():
            (self.state / 'workspace').mkdir(parents=True, exist_ok=True)
            shutil.copy(kwargs['workspace_out'], self.state / 'workspace' / ('%s.tgz' % info['id']))
        saved = self._save_attempt(record)
        if saved.get('route_refused'):
            raise RouteRefused(saved)
        return saved

    def _rule_policy(self, before: str, generation: int) -> dict:
        """Apply the run's rule learning to what the improver committed. none: rules.json stays as it was; keep and
        tools-first: new rules are stamped added = this generation; expire: also delete rules whose life is over.
        Commits its own changes; returns what changed."""
        learning, path = self.config.rule_learning, self.repo / 'rules.json'

        def text_at(rev):
            try:
                return harness_mod.git(self.repo, 'show', '%s:rules.json' % rev)
            except subprocess.CalledProcessError:
                return None
        old_text, new_text = text_at(before), text_at('HEAD')
        old_rules = rules_mod.load(old_text)[0]
        old_ids = {r['id'] for r in old_rules}
        result = {'learning': learning, 'before': rules_mod.counts(old_rules), 'actions': []}
        if learning == 'none':
            if new_text != old_text:
                if old_text is None:
                    harness_mod.git(self.repo, 'rm', '-q', 'rules.json')
                else:
                    path.write_text(old_text, encoding='utf-8')
                    harness_mod.git(self.repo, 'add', 'rules.json')
                harness_mod.git(self.repo, 'commit', '-q', '-m', 'runner: rules.json is fixed in this run '
                                '(rule learning: none)')
                result['actions'].append('reverted the improver\'s changes to rules.json')
        elif new_text:
            try:
                data = json.loads(new_text)
            except ValueError:
                data = None
            items = data.get('rules') if isinstance(data, dict) else None
            if isinstance(items, list):
                kept, stamped, expired, changed = [], [], [], False
                for item in items:
                    if not isinstance(item, dict):
                        kept.append(item)
                        continue
                    added = item.get('added')
                    if item.get('id') not in old_ids:
                        if added != generation:
                            item['added'] = generation
                            stamped.append(item.get('id'))
                            changed = True
                    elif not isinstance(added, int) or isinstance(added, bool) or not 0 <= added <= generation:
                        item['added'] = min(max(added, 0), generation) if isinstance(added, int) and not isinstance(
                            added, bool) else 0
                        changed = True
                    if learning == 'expire':
                        life = item.get('expires_after')
                        if not (isinstance(life, int) and not isinstance(life, bool) and life >= 1):
                            life = self.config.rule_expiry
                        if generation - int(item.get('added') or 0) >= life:
                            expired.append(item.get('id'))
                            changed = True
                            continue
                    kept.append(item)
                if changed:
                    data['rules'] = kept
                    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
                    harness_mod.git(self.repo, 'add', 'rules.json')
                    harness_mod.git(self.repo, 'commit', '-q', '-m', 'runner: rules for generation %d (learning %s): '
                                    'stamped %s; expired %s' % (generation, learning, ', '.join(map(str, stamped))
                                                                or 'none', ', '.join(map(str, expired)) or 'none'))
                result.update(stamped=stamped, expired=expired)
        after = rules_mod.load(text_at('HEAD'))[0]
        after_ids = {r['id'] for r in after}
        result.update(after=rules_mod.counts(after), new_ids=sorted(after_ids - old_ids),
                      gone_ids=sorted(old_ids - after_ids))
        return result

    def _overlay(self, info: dict, member_md: str, attempt_dir: Path) -> str:
        """For agents other than the OrgAgent the harness reaches them as text before the task instruction."""
        target = attempt_dir / 'task'
        shutil.copytree(info['dir'], target)
        (target / 'instruction.md').write_text(member_md.strip() + '\n\n# Task\n\n' + info['instruction'],
                                               encoding='utf-8')
        return target.as_posix()

    def _save_attempt(self, record: dict) -> dict:
        record['ended'] = time.time()
        self.attempts.append(record)
        with (self.run_dir / 'attempts.jsonl').open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(record, ensure_ascii=False, default=str) + '\n')
        print(json.dumps({'attempt': record['attempt'], 'task': record['task'], 'reward': record.get('reward'),
                          'harness': record['harness_commit'][:7], 'exception': record.get('exception')},
                         ensure_ascii=False), flush=True)
        return record

    # ------------------------------------------------------------------------------------------------ improve
    def improve(self, records: list[dict], step: str, target: str) -> dict:
        memory = self.switches['improver_memory']
        feedback = self.repo / '.feedback'
        if memory == 'clear':
            self.improver_session = None
            if feedback.exists():
                shutil.rmtree(feedback)
            template_notes = (Path(self.config.harness_start) if self.config.harness_start else TEMPLATE) / 'NOTES.md'
            current = (self.repo / 'NOTES.md').read_text(encoding='utf-8') if (self.repo / 'NOTES.md').exists() else ''
            fresh = template_notes.read_text(encoding='utf-8') if template_notes.exists() else ''
            if current != fresh:
                (self.repo / 'NOTES.md').write_text(fresh, encoding='utf-8')
                harness_mod.git(self.repo, 'add', 'NOTES.md')
                harness_mod.git(self.repo, 'commit', '-q', '-m', 'runner: clear improver notes (improver memory = clear)')
        steps = []
        for record in records:
            if record.get('skipped'):
                continue
            improver_mod.write_feedback(self.repo, record['attempt'], record,
                                        self.tasks[Path(record['task_dir']).as_posix()]['instruction'])
            steps.append(record['attempt'])
        history = '\n'.join('  %s %s harness %s: reward %s' % (a['attempt'], a['task'], a['harness_commit'][:7],
                                                                a.get('reward')) for a in self.attempts) or '  (none)'
        generation = len(self.improvements) + 1     # the harness generation this improvement produces
        has_rules = (self.repo / 'rules.json').exists()
        note = improver_mod.rules_note(self.config.rule_learning, generation, self.config.rule_expiry, has_rules)
        org = improver_mod.org_note(bool(self.budget), bool(self.checks))
        brief = improver_mod.brief_note(self.brief_text())
        cli = member_cli_path(self.config.improver_cli)
        prompt = improver_mod.PROMPT.format(model=self.config.model, target=target,
                                            feedback_lines=improver_mod.feedback_lines(steps), history=history,
                                            rules_note=('\n' + note + '\n') if note else '',
                                            org_note=('\n' + org + '\n') if org else '',
                                            brief_note=('\n' + brief + '\n') if brief else '',
                                            commit_step=improver_mod.commit_step(cli))
        if self.config.dry:
            outcome = improver_mod.stand_in(self.repo, step, add_rule=self.config.rule_learning != 'none')
        else:
            outcome = improver_mod.run(self.repo, self.config.improver_model, self.config.route, self.state, prompt,
                                       self.config.improver_seconds, self.run_dir / 'improve' / ('%s.jsonl' % step),
                                       resume_session=self.improver_session if memory != 'clear' else None, cli=cli)
            if memory in ('keep', 'clear-per-task') and outcome.get('session'):
                self.improver_session = outcome['session']
        outcome['rules'] = self._rule_policy(outcome['commit_before'], generation)
        outcome['commit_after'] = harness_mod.head(self.repo)
        outcome.update({'step': step, 'after_attempts': [r['attempt'] for r in records], 'target': target,
                        'improver_memory': memory, 'generation': generation,
                        'stats': harness_mod.stats(self.repo, 'HEAD', against=outcome['commit_before'])})
        self.improvements.append(outcome)
        with (self.run_dir / 'improve.jsonl').open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(outcome, ensure_ascii=False, default=str) + '\n')
        return outcome

    # ------------------------------------------------------------------------------------------------ modes
    def stream_step(self, i: int, task: str, k: int, last: bool) -> dict:
        """One step of a joint-keep / joint-clear stream: attempt k on task i, then an improvement for the next task
        (none after the last step unless improve_last). Runner.run and ArmRun both go through it."""
        record = self.attempt(task, 't%d-%s-%d' % (i, Path(task).name, k))
        if not last or self.config.improve_last:
            self.improve([record], 'after-%s' % record['attempt'], 'the next task (a different task from the same '
                         'kind of work; you will not see it in advance)')
        return record

    def run(self) -> Path:
        self.start()
        config, tasks = self.config, list(self.config.tasks)
        try:
            if config.mode == 'solve':
                for task in tasks:
                    for k in range(config.attempts):
                        self.attempt(task, 'solve-%s-%d' % (Path(task).name, k), improvable=False)
            elif config.mode == 'improve':
                for g in range(config.generations):
                    records = [self.attempt(task, 'g%d-%s' % (g, Path(task).name)) for task in tasks]
                    if g < config.generations - 1 or config.improve_last:
                        self.improve(records, 'g%d' % g, 'the same training tasks in the next generation')
                final = harness_mod.head(self.repo)
                for task in config.holdout:
                    for rev, label in ((self.h0, 'start'), (final, 'final')):
                        if label == 'final' and rev == self.h0:
                            continue
                        self.attempt(task, 'holdout-%s-%s' % (label, Path(task).name), rev=rev, improvable=False)
            elif config.mode in ('joint-keep', 'joint-clear'):
                for i, task in enumerate(tasks):
                    for k in range(config.attempts):
                        self.stream_step(i, task, k, last=i == len(tasks) - 1 and k == config.attempts - 1)
            elif config.mode == 'joint-reset':
                for i, task in enumerate(tasks):
                    harness_mod.git(self.repo, 'checkout', '-q', '-B', 'task-%d' % i, self.h0)
                    self.improver_session = None
                    feedback = self.repo / '.feedback'
                    if feedback.exists():
                        shutil.rmtree(feedback)
                    for g in range(config.generations):
                        record = self.attempt(task, 't%d-%s-g%d' % (i, Path(task).name, g))
                        if g < config.generations - 1 or config.improve_last:
                            self.improve([record], 't%d-g%d' % (i, g), 'the same task in the next attempt')
        except RouteRefused as error:
            write_stop(self.run_dir, error)
            raise
        finally:
            report_mod.write(self.run_dir)
        return self.run_dir


ARM_SETTING_KEYS = ('rules', 'rule_learning', 'rule_expiry', 'improver_brief')


def arm_folder(vary: str, value: str) -> str:
    return re.sub(r'[^A-Za-z0-9_.-]', '-', '%s-%s' % (vary.replace('_', '-'), value))


class ArmRun:
    """A bureaucracy mode (modes.ARM_MODES): its base mode once per arm, each in run_dir/arms/<arm>/ with its own
    harness, state and report; the arms differ in one setting, or (a mode with presets, such as shed) each arm is a
    preset of settings and takes the keys it leaves out of `from_run` from the run itself. Arms alternate task by task
    (so a run stopped early has every arm equally far). In a stream-based mode (joint-keep, joint-clear) each arm's step
    on a task is its attempt and then its improvement, and the arm order rotates by task (the arm that went first on
    task i goes last on task i + n - 1), so the arms are compared in the same hours and in every position."""

    def __init__(self, config: RunConfig, arms: list[str] | None = None):
        self.spec = modes.ARM_MODES[config.mode]
        self.config = config
        self.arms = list(arms or self.spec['arms'])
        self.run_dir = Path(config.run_dir).resolve()
        self.runners: list[tuple[str, Runner]] = []
        presets = self.spec.get('presets')
        for value in self.arms:
            settings = dict(self.spec['fixed'])
            if presets is None:
                settings[self.spec['vary']] = value
            else:
                if value not in presets:
                    raise ValueError('mode %s has the arms %s, not %r' % (config.mode, ', '.join(presets), value))
                settings.update(presets[value])
                for key in self.spec.get('from_run', ()):
                    if key not in presets[value] and getattr(config, key) in (None, '', 'none'):
                        raise ValueError('arm %s of mode %s takes %s from the run: pass --%s' % (
                            value, config.mode, key, key.replace('_', '-')))
            sub = dataclasses.replace(config, mode=self.spec['base'],
                                      run_dir=str(self.run_dir / 'arms' / arm_folder(self.spec['vary'], value)),
                                      **settings)
            self.runners.append((value, Runner(sub)))

    def run(self) -> Path:
        if self.run_dir.exists() and any(self.run_dir.iterdir()):
            raise FileExistsError('run folder %s already exists and is not empty' % self.run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        record = dict(dataclasses.asdict(self.config), base=self.spec['base'], vary=self.spec['vary'],
                      arms=self.arms, fixed=self.spec['fixed'], started=time.time(),
                      arm_dirs={value: runner.run_dir.as_posix() for value, runner in self.runners})
        if self.spec.get('presets') is not None:
            # what each arm actually got (its preset plus what it took from the run)
            record['arm_settings'] = {value: {key: getattr(runner.config, key) for key in ARM_SETTING_KEYS}
                                      for value, runner in self.runners}
        (self.run_dir / 'config.json').write_text(json.dumps(record, ensure_ascii=False, indent=1),
                                                  encoding='utf-8')
        try:
            if self.spec['base'] == 'solve':
                for _, runner in self.runners:
                    runner.start()
                try:
                    for task in self.config.tasks:
                        for k in range(self.config.attempts):
                            for _, runner in self.runners:
                                runner.attempt(task, 'solve-%s-%d' % (Path(task).name, k), improvable=False)
                finally:
                    for _, runner in self.runners:
                        report_mod.write(runner.run_dir)
            elif self.spec['base'] in ('joint-keep', 'joint-clear'):
                # Until 2026-12-03 stream arms ran one whole stream after the other, hours apart; on 2026-12-01 every
                # harness version scored ~0.7 phases lower in a session hours away from its line's own runs, so
                # levels measured hours apart are not comparable.
                for _, runner in self.runners:
                    runner.start()
                tasks, n = list(self.config.tasks), len(self.runners)
                try:
                    for i, task in enumerate(tasks):
                        order = self.runners[i % n:] + self.runners[:i % n]
                        for k in range(self.config.attempts):
                            last = i == len(tasks) - 1 and k == self.config.attempts - 1
                            for _, runner in order:
                                runner.stream_step(i, task, k, last)
                finally:
                    for _, runner in self.runners:
                        report_mod.write(runner.run_dir)
            else:
                for _, runner in self.runners:
                    runner.run()
        except RouteRefused as error:
            write_stop(self.run_dir, error)
            raise
        finally:
            report_mod.write_arms(self.run_dir)
        return self.run_dir
