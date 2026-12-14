"""Run a registered comparison of organizations: several arms on many tasks, block by block, within the model quota.

A block is one task with every arm at the same time, so that a change of the model or of the machine over the day meets
all arms alike. With "screen" one arm runs first and the block only starts when its score leaves room (admission
condition 8); the screening arm is an extra run, so the selection does not touch the arms that are compared. The next
task is screened while a block runs. Before every screening and every block the remaining weekly quota is read (`agy
usage`); below "reserve" nothing new starts, the running attempts finish, and the script ends with code 7. With
"five_hour" a start also waits until that much of the five-hour limit is left: a limit that runs out in the middle cuts
every arm that runs. A block starts with all its arms or not at all. An attempt that the route cut (quota, sign-in) is void: its folder is put aside and the
attempt is run again after the next start; blocks.json says how many minutes the starts of a block lie apart. Results
that exist are never repeated, so the same command resumes a run.

Usage:
  run_plan.py OUT_DIR --register       writes plan.json from OUT_DIR/draft.json, once, with the code's commit and the time
  run_plan.py OUT_DIR [--wait-quota N] runs or resumes it; with --wait-quota first waits until N % of the quota is left
draft.json:
  preview       the worktree whose code runs; orgbench_preview/, bin/, harness_template/ and rulebooks/ must not change
  common_args   arguments of `python -m orgbench_preview run` for every attempt
  arms          name -> further arguments
  screen        optional {"arm": name, "args": [...], "low": 0.05, "high": 0.9}: strictly between the two goes on
  blocks        how many blocks to run
  task_dir      folder of the task folders
  tasks         the tasks in their order, or
  intake        {"order", "state", "ported", "parts", "skip"}: ProgramBench's order file, the intake's pb-admitted.json,
                and the folders apply_parts.py needs; a task that is not decided yet is waited for
  quota         optional {"row": "Gemini Models", "reserve": 25, "five_hour": 35}, percent; five_hour is optional
  floor_gib     optional free space that an image pull must leave on each disk, 160 when left out
  question, predictions, decision   text, kept in the plan
Writes OUT_DIR/run.log, blocks.json and <number>-<task>-<arm>/ with result.json.
"""
import argparse
import concurrent.futures
import json
import os
import subprocess
import sys
import time
from pathlib import Path

CODE = ('orgbench_preview', 'bin', 'harness_template', 'rulebooks')
HIDDEN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
GROUP = getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
PAUSED, REFUSED, BROKEN, CHANGED = 7, 5, 4, 3


def iso(t=None):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(t if t is not None else time.time()))


def limit_left(text, row='Gemini Models', kind='weekly'):
    """Percent of one limit ('weekly' or 'five hour') that `agy usage` says is left for one model group; 100 for a limit
    that is switched off, None when the text does not say."""
    for line in text.splitlines():
        cells = [c.strip() for c in line.split('\t')]
        if len(cells) >= 3 and cells[0] == row and cells[1].lower().startswith(kind):
            if cells[2].lower() == 'disabled':
                return 100.0
            try:
                return float(cells[2].rstrip('%'))
            except ValueError:
                return None
    return None


class Plan:
    def __init__(self, out):
        self.out = Path(out).resolve()
        self.plan = None
        self.stop = 0

    # --- registration -------------------------------------------------------------------------------------------------
    def git(self, *args):
        done = subprocess.run(['git', *args], cwd=self.plan['preview'], capture_output=True, timeout=60, creationflags=HIDDEN)
        return done.returncode, done.stdout.decode('utf-8', 'replace').strip()

    def register(self):
        if (self.out / 'plan.json').exists():
            raise SystemExit('already registered')
        self.plan = json.loads((self.out / 'draft.json').read_text(encoding='utf-8'))
        missing = [k for k in ('preview', 'common_args', 'arms', 'blocks', 'task_dir', 'predictions', 'decision')
                   if k not in self.plan]
        if missing or ('tasks' in self.plan) == ('intake' in self.plan):
            raise SystemExit('draft.json lacks %s' % (missing or 'one of tasks and intake'))
        code, head = self.git('rev-parse', 'HEAD')
        dirty = self.git('status', '--porcelain', '--', *CODE, 'scripts')[1]
        if code or dirty:
            raise SystemExit('the code is not committed: %s' % dirty)
        self.plan.update(registered_utc=iso(), preview_commit=head)
        (self.out / 'plan.json').write_text(json.dumps(self.plan, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
        self.say('registered: %d blocks, arms %s; code %s' % (self.plan['blocks'], ', '.join(self.plan['arms']), head[:7]))

    def say(self, text):
        line = '%s %s' % (iso(), text)
        print(line, flush=True)
        with open(self.out / 'run.log', 'a', encoding='utf-8') as f:
            f.write(line + '\n')

    # --- the quota ----------------------------------------------------------------------------------------------------
    def quota(self, kind='weekly'):
        """Percent left of the plan's model group; None when it cannot be read."""
        row = (self.plan.get('quota') or {}).get('row', 'Gemini Models')
        try:
            done = subprocess.run(['agy', 'usage'], capture_output=True, timeout=120, creationflags=HIDDEN,
                                  stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return limit_left(done.stdout.decode('utf-8', 'replace'), row, kind)

    def wait_for_quota(self, percent, every=300):
        left = self.quota()
        if left is not None and left >= percent:
            return
        self.say('waiting until %g %% of the weekly quota is left; now %s' % (percent, left))
        while left is None or left < percent:
            time.sleep(every)
            left = self.quota()
        self.say('weekly quota left: %g %%' % left)

    def wait_for_window(self, name, every=120):
        """Wait until enough of the five-hour limit is left for a whole block. Five unreadable answers in a row end the
        wait: the weekly limit and the runs themselves say more then."""
        need, unread, told = (self.plan.get('quota') or {}).get('five_hour'), 0, False
        while need is not None and not self.stop:
            left = self.quota('five hour')
            unread = unread + 1 if left is None else 0
            if unread >= 5 or (left is not None and left >= need):
                break
            if not told:
                self.say('%s waits: %s %% of the five-hour limit left, a start needs %g %%' % (name, left, need))
                told = True
            time.sleep(every)

    def may_start(self, name):
        """False, with the stop code set, when the quota's reserve is reached."""
        self.wait_for_window(name)
        if self.stop:
            return False
        reserve = (self.plan.get('quota') or {}).get('reserve')
        left = self.quota() if reserve is not None else None
        if left is not None and left < reserve:
            self.say('paused before %s: %g %% of the weekly quota left, the reserve is %g %%' % (name, left, reserve))
            self.stop = self.stop or PAUSED
            return False
        if left is not None:
            self.say('%s starts; weekly quota left %g %%' % (name, left))
        else:
            self.say('%s starts' % name)
        return True

    # --- attempts -----------------------------------------------------------------------------------------------------
    def pull(self, task):
        """Have the task's image before the attempt, so that no attempt waits for the registry; the error, or None."""
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import tomllib

        import admission_dynamic as admission
        toml = Path(self.plan['task_dir']) / task / 'task.toml'
        image = tomllib.loads(toml.read_text(encoding='utf-8'))['environment'].get('docker_image')
        return admission.ensure_image(admission.Run(self.out, self.plan.get('floor_gib', 160)), image)[1] if image else None

    def launch(self, task, folder, extra):
        """Run one attempt with the preview; returns its record (None: it left none)."""
        cmd = [sys.executable, '-m', 'orgbench_preview', 'run', '--tasks', str(Path(self.plan['task_dir']) / task),
               '--run-dir', str(folder), *self.plan['common_args'], *extra]
        with open(self.out / (folder.name + '.stdout.txt'), 'w', encoding='utf-8') as out:
            code = subprocess.run(cmd, cwd=self.plan['preview'], env=dict(os.environ, PYTHONUTF8='1'), stdout=out,
                                  stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=GROUP | HIDDEN).returncode
        path = folder / 'attempts.jsonl'
        rows = [json.loads(x) for x in path.read_text(encoding='utf-8').splitlines() if x] if path.exists() else []
        if not rows:
            return None
        keep = ('task', 'rewards', 'reward', 'seconds', 'finished_before_limit', 'exception', 'usage', 'models_returned',
                'relaunches', 'route_refused')
        return dict({k: rows[-1].get(k) for k in keep}, exit=code)

    def folder(self, number, task, arm):
        return self.out / ('%02d-%s-%s' % (number, task, arm))

    def attempt(self, number, task, arm, extra, allowed=False):
        """The result of one attempt, from disk or by running it; None when the run has to stop. allowed: the quota was
        read for the whole block."""
        folder = self.folder(number, task, arm)
        if (folder / 'result.json').exists():
            return json.loads((folder / 'result.json').read_text(encoding='utf-8'))
        if not allowed and (self.stop or not self.may_start(folder.name)):
            return None
        if folder.exists():
            self.put_aside(folder, 'it has no result')
        if self.git('diff', '--quiet', self.plan['preview_commit'], '--', *CODE)[0]:
            self.say('stop: the preview code differs from %s' % self.plan['preview_commit'][:7])
            self.stop = CHANGED
            return None
        error = self.pull(task)
        if error:
            self.say('stop: no image for %s: %s' % (task, error))
            self.stop = self.stop or BROKEN
            return None
        started = time.time()
        result = self.launch(task, folder, extra)
        if result is None:
            self.say('stop: %s left no attempt record' % folder.name)
            self.stop = self.stop or BROKEN
            return None
        if result.get('route_refused'):
            self.say('stop: the route cut %s: %s' % (folder.name, str(result['route_refused'])[:300]))
            self.stop = REFUSED
            self.put_aside(folder, 'the route cut it')
            return None
        result.update(arm=arm, number=number, started=round(started, 1), started_utc=iso(started))
        (folder / 'result.json').write_text(json.dumps(result, indent=1) + '\n', encoding='utf-8')
        rewards = result['rewards'] or {}
        self.say('%s: %s, compiled %s, %s s, exception %s' % (
            folder.name, ' '.join('%s %s' % (k, rewards[k]) for k in ('pass_rate', 'f2p_pass_rate', 'resolved', 'reward')
                                  if k in rewards), rewards.get('compiled'), result['seconds'], result['exception']))
        return result

    def put_aside(self, folder, why):
        count = 1
        while folder.with_name('%s.void-%d' % (folder.name, count)).exists():
            count += 1
        folder.rename(folder.with_name('%s.void-%d' % (folder.name, count)))
        self.say('%s is void (%s)' % (folder.name, why))

    @staticmethod
    def score(result):
        rewards = result.get('rewards') or {}
        return next((rewards[k] for k in ('pass_rate', 'f2p_pass_rate', 'reward') if rewards.get(k) is not None), None)

    # --- tasks --------------------------------------------------------------------------------------------------------
    def tasks(self):
        """(number, task) in the plan's order."""
        if 'tasks' in self.plan:
            yield from enumerate(self.plan['tasks'], 1)
            return
        intake = self.plan['intake']
        order = json.loads(Path(intake['order']).read_text(encoding='utf-8'))['order']
        for number, instance in enumerate(order, 1):
            row = self.decided(intake, instance)
            if row is None:
                return
            task, state = row
            if task in (intake.get('skip') or []):
                continue
            if not (state['admitted'] and state['suits']):
                self.say('task %d, %s, is left out: %s' % (number, instance, state.get('why') if not state['admitted']
                                                           else state.get('parts')))
                continue
            if not (Path(self.plan['task_dir']) / task).exists():
                done = subprocess.run([sys.executable, '-I', '-S', '-B', '-X', 'utf8',
                                       str(Path(self.plan['preview']) / 'scripts' / 'apply_parts.py'), intake['ported'],
                                       intake['parts'], self.plan['task_dir'], '--tasks', task],
                                      capture_output=True, creationflags=HIDDEN)
                if done.returncode:
                    raise SystemExit('apply_parts.py failed: %s' % (done.stdout + done.stderr).decode('utf-8', 'replace')[-600:])
            yield number, task

    def decided(self, intake, instance):
        """(task, the intake's verdict), waiting for it; None when the run has to stop."""
        while not self.stop:
            state = json.loads(Path(intake['state']).read_text(encoding='utf-8'))
            row = next(((t, s) for t, s in state.items() if s['instance'] == instance), None)
            if row and not (row[1]['admitted'] and row[1]['suits'] is None):     # admitted without a part list: not yet
                return row
            ported = Path(intake['ported']) / 'ported.jsonl'
            last = [r for r in map(json.loads, ported.read_text(encoding='utf-8').splitlines()) if r['ported_from'] == instance]
            if last and 'error' in last[-1]:
                return instance, {'admitted': False, 'why': last[-1]['error'], 'suits': None}
            time.sleep(30)
        return None

    def screened(self, feed):
        """The next (number, task) whose screening score leaves room; None at the end or at a stop."""
        screen = self.plan.get('screen')
        for number, task in feed:
            if not screen:
                return number, task
            result = self.attempt(number, task, screen['arm'], screen['args'])
            if result is None:
                return None
            score = self.score(result)
            if score is not None and screen['low'] < score < screen['high']:
                return number, task
            self.say('%s leaves no room: %s' % (task, score))
        return None

    def block(self, number, task, running):
        """Every arm of one task at the same time; the results, or None when the run has to stop."""
        arms = self.plan['arms']
        if any(not (self.folder(number, task, a) / 'result.json').exists() for a in arms):
            if self.stop or not self.may_start('block %s' % task):
                return None
        results = list(running.map(lambda arm: self.attempt(number, task, arm, arms[arm], allowed=True), arms))
        return None if any(r is None for r in results) else results

    # --- the run ------------------------------------------------------------------------------------------------------
    def run(self):
        self.plan = json.loads((self.out / 'plan.json').read_text(encoding='utf-8'))
        self.say('start: %s %s' % (Path(__file__).resolve().as_posix(), self.out.as_posix()))
        feed, blocks = self.tasks(), []
        with concurrent.futures.ThreadPoolExecutor(1) as screening, \
                concurrent.futures.ThreadPoolExecutor(len(self.plan['arms'])) as running:
            coming = screening.submit(self.screened, feed)
            while len(blocks) < self.plan['blocks']:
                got = coming.result()
                if got is None:
                    break
                coming = screening.submit(self.screened, feed) if len(blocks) + 1 < self.plan['blocks'] else None
                number, task = got
                results = self.block(number, task, running)
                if results is None:
                    break
                starts = [r['started'] for r in results if r.get('started')]
                blocks.append({'number': number, 'task': task, **dict(zip(self.plan['arms'], map(self.score, results))),
                               'minutes_apart': round((max(starts) - min(starts)) / 60, 1) if starts else None})
                (self.out / 'blocks.json').write_text(json.dumps(blocks, indent=1) + '\n', encoding='utf-8')
                self.say('block %d of %d: %s' % (len(blocks), self.plan['blocks'], blocks[-1]))
            if coming:
                coming.result()
        self.say('done: %d blocks' % len(blocks) if len(blocks) == self.plan['blocks'] else
                 'ended with code %d after %d of %d blocks' % (self.stop, len(blocks), self.plan['blocks']))
        return 0 if len(blocks) == self.plan['blocks'] else self.stop


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('out', type=Path)
    parser.add_argument('--register', action='store_true')
    parser.add_argument('--wait-quota', type=float)
    args = parser.parse_args(argv[1:])
    plan = Plan(args.out)
    if args.register:
        plan.register()
        return 0
    if args.wait_quota:
        plan.plan = json.loads((plan.out / 'plan.json').read_text(encoding='utf-8'))
        plan.wait_for_quota(args.wait_quota)
    return plan.run()


if __name__ == '__main__':
    sys.exit(main(sys.argv))
