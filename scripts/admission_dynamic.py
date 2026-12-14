"""Dynamic admission check of Harbor tasks for OrgBench (docs/admission.md, conditions 5 and 6): the parts that need
containers. For each selected task:

  copy     an admission copy of the task under OUT_DIR/tasks/<source>/<task>/: task.toml with
           [environment].network_mode = "no-network" (OrgBench runs tasks offline) and, when the agent image is
           unpinned, the digest of the local image written in (pulled first if missing); instruction.md,
           environment/, tests/ and solution/ copied (Harbor refuses input folders that resolve outside the task
           folder, so links to the originals do not work); the copy must pass Harbor's own task check
           (Task.is_valid_dir, run in a child process with Harbor's Python), also with --prepare-only;
  scan     the agent image, offline: answer files (ANSWER_PATHS, ANSWER_NAMES) and, in the image's own work directory
           or the repository a ported task names ([metadata.orgbench_port] repository), git history that reaches past
           the start: commit count, tags, and every commit in [metadata.orgbench_port] forbidden_commits, which must
           not be there (even unreachable);
  runs     Harbor's oracle agent (reference solution) and nop agent (empty attempt) REPEAT times each, offline, with
           the agent and verifier time limits scaled by the given multipliers; a backstop timeout kills a stuck run
           and removes only that run's own containers (by its Compose project label). Harbor refuses an offline run
           when its egress-control probe fails (it never runs it online); such a refusal is retried twice. Harbor
           runs in a console of its own; this script logs and ignores Ctrl+C / Ctrl+Break (stop it with taskkill).
           A rerun never reuses a job folder (-tryN suffix).
  base     with --base-ve KEY=VALUE (repeatable), the nop runs pass these settings to the verifier, which then grades
           the starting code instead of reporting a missing patch (LoLBench: LOLBENCH_MODE=validate_pre). Besides
           reward 0 it must report f2p_pass_rate 0 and p2p_pass_rate 1;
  answer   with --oracle-ve KEY=VALUE (repeatable), the oracle runs pass these settings to the verifier (ProgramBench:
           ORGBENCH_REFERENCE=1, which lets the reference solution hand in the original program);
  probe    with --probe, one more run per task with the network probe agent (scripts/admission_probe_agent.py), which
           tries to fetch public HTTPS pages from the agent's container instead of solving; outcome offline / online /
           none (no client in the image) / missing (no probe log).
A task passes when every oracle run gets full marks (reward >= 0.999), every nop run gets 0, and the scan ran and
found no answer files; with --probe also when the probe did not find the internet reachable (online or missing fail;
none is recorded and does not fail). A run Harbor never started (no trial folder) or a failed scan is an error, not a failed task:
the task's record has "error" and "pass": null, and a rerun tries it again. Two tasks in a row with such an error stop
the whole run (a broken setup, not broken tasks). Results: OUT_DIR/admission-dynamic.jsonl (one line per task,
appended as each task finishes, so a stopped run keeps what it has; tasks already decided in the file are skipped on
a rerun) and OUT_DIR/admission-dynamic.log.
Before every task, free space on the disks of OUT_DIR and of the home folder (Docker's images) must be at least
--floor-gib (otherwise it stops). With --remove-pulled the
task's image is removed again after the task is decided, when this run pulled it (--keep-image TASK keeps one). It
never touches containers it did not start. Before every task it also waits, up to 30 minutes (otherwise it stops), until no container
runs. With --own-folder NAME (repeatable) it waits only for Harbor trials of our own runs, i.e. trial projects
(<task>__<id>__env) with a container that bind-mounts a path with a folder of that name; other trials run
alongside and are recorded per task under "alongside", and containers outside Compose never count.

Usage: python -I -S -B -X utf8 scripts/admission_dynamic.py STATIC.jsonl OUT_DIR --tasks SOURCE:TASK [...]
       [--repeat 1] [--agent-multiplier 0.25] [--verifier-multiplier 1.0] [--floor-gib 200] [--probe]
       [--own-folder NAME ...] [--base-ve KEY=VALUE ...] [--oracle-ve KEY=VALUE ...] [--remove-pulled] [--keep-image TASK ...]
       (--tasks SOURCE:* takes every task of that source in STATIC.jsonl)
"""
import argparse
import json
import re
import shutil
import signal
import subprocess
import sys
import time
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = Path(__file__).resolve().parent
PROBE_AGENT = 'admission_probe_agent:NetworkProbeAgent'   # Harbor imports it from SCRIPTS (on PYTHONPATH for that run)
sys.path.insert(0, str(ROOT))
from orgbench_preview import harbor_io  # noqa: E402  (job parsing and the Harbor path; read-only use)

GIB = 2 ** 30


def iso(t=None):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(t if t is not None else time.time()))


class Run:
    def __init__(self, out, floor):
        self.out = out
        self.floor = floor

    def say(self, text):
        line = '%s %s' % (iso(), text)
        print(line, flush=True)
        with open(self.out / 'admission-dynamic.log', 'a', encoding='utf-8') as f:
            f.write(line + '\n')

    def disk_ok(self):
        disks = sorted({Path(self.out).resolve().anchor, Path.home().anchor})      # / on Linux, the drives on Windows
        free = {d: round(shutil.disk_usage(d).free / GIB, 1) for d in disks}
        return min(free.values()) >= self.floor, free


def docker(args, timeout):
    try:
        proc = subprocess.run(['docker'] + args, capture_output=True, timeout=timeout)
        return proc.returncode, proc.stdout.decode('utf-8', errors='replace'), proc.stderr.decode('utf-8', 'replace')
    except subprocess.TimeoutExpired:
        return None, '', 'timeout'


# Harbor's trial containers form a Compose project named <task>__<id>__env; its main container bind-mounts the trial's
# agent/, verifier/ and logs folders from the job folder on the host (the egress sidecar mounts nothing).
TRIAL_FORMAT = '{{.ID}}|{{.Label "com.docker.compose.project"}}'
MOUNTS_FORMAT = '{{index .Config.Labels "com.docker.compose.project"}}|{{range .Mounts}}{{.Source}};{{end}}'


def folders_of(source):
    """The folder names on the path of a bind-mount source, in lower case."""
    return set(source.strip().replace('\\', '/').lower().split('/')) - {''}


def blocking_containers(own_folders, run_docker=None):
    """What the wait before a task waits for, and what runs beside it: (blocking, alongside).

    Without own_folders (the default, the old rule): every running container blocks; alongside is [].
    With own_folders (--own-folder): only Harbor trial projects of our own runs block, i.e. those with a container
    that bind-mounts a path with a folder of one of these names (compared in lower case); other trial projects come
    back as alongside, and containers without a Compose project are left out. When
    the mounts cannot be read, every trial blocks. blocking is None when docker does not answer."""
    run_docker = run_docker or docker
    if not own_folders:
        code, out, _ = run_docker(['ps', '-q'], 120)
        return (out.split() if code == 0 else None), []
    code, out, _ = run_docker(['ps', '--format', TRIAL_FORMAT], 120)
    if code != 0:
        return None, []
    trials = {}
    for line in out.splitlines():
        cid, _, project = line.strip().partition('|')
        if cid and project.endswith('__env'):
            trials.setdefault(project, []).append(cid)
    if not trials:
        return [], []
    code, text, _ = run_docker(['inspect', '--format', MOUNTS_FORMAT] + [c for ids in trials.values() for c in ids],
                               120)
    if code != 0 or not text.strip():
        return sorted(trials), []
    own = {name.lower() for name in own_folders}
    mine = set()
    for line in text.splitlines():
        project, _, sources = line.strip().partition('|')
        if project in trials and any(folders_of(s) & own for s in sources.split(';') if s.strip()):
            mine.add(project)
    return sorted(mine), sorted(set(trials) - mine)


def toml_set(text, table, key, value):
    """Set key = "value" in [table] of a TOML text, line by line: replace the key's line inside the table (up to the
    next line that starts a table, sub-tables included), else insert it right under the table header; append the
    table when it is missing. The caller checks the result with tomllib."""
    line = '%s = "%s"' % (key, value)
    lines = text.splitlines()
    header = next((i for i, x in enumerate(lines) if x.strip() == '[%s]' % table), None)
    if header is None:
        return text.rstrip('\n') + '\n\n[%s]\n%s\n' % (table, line)
    end = next((j for j in range(header + 1, len(lines)) if lines[j].lstrip().startswith('[')), len(lines))
    for j in range(header + 1, end):
        if re.match(r'\s*%s\s*=' % re.escape(key), lines[j]):
            lines[j] = line
            break
    else:
        lines.insert(header + 1, line)
    return '\n'.join(lines) + '\n'


# Harbor's own check of a task folder, run in a child process with Harbor's Python (this script runs with -S, so
# Harbor is not importable here); prints {"valid": bool, "error": "..."}.
HARBOR_TASK_CHECK = r'''
import json, sys
from pathlib import Path
from harbor.models.task.config import TaskConfig
from harbor.models.task.paths import TaskPaths
from harbor.models.task.task import Task
folder = Path(sys.argv[1])
out = {"valid": bool(Task.is_valid_dir(folder))}
if not out["valid"]:
    paths = TaskPaths(folder)
    try:
        config = TaskConfig.model_validate_toml(paths.config_path.read_text())
        Task._validate_input_paths(config, paths)
        Task._validate_tests(config, paths)
        out["error"] = "invalid (no exception from the individual checks)"
    except Exception as error:
        out["error"] = "%s: %s" % (type(error).__name__, error)
print(json.dumps(out))
'''


def harbor_task_check(folder):
    # -X utf8: Harbor itself runs with PYTHONUTF8=1 (see harbor_run_once) and reads task.toml with the default
    # encoding; -I would drop that variable, and the Windows locale (GBK) cannot read UTF-8 task files.
    try:
        proc = subprocess.run([sys.executable, '-I', '-X', 'utf8', '-c', HARBOR_TASK_CHECK, str(folder)],
                              capture_output=True, timeout=300)
    except subprocess.TimeoutExpired:
        return False, 'Harbor task check timed out'
    try:
        verdict = json.loads(proc.stdout.decode('utf-8', 'replace').strip().splitlines()[-1])
    except (ValueError, IndexError):
        return False, 'Harbor task check failed: %s' % proc.stderr.decode('utf-8', 'replace').strip()[-300:]
    return bool(verdict.get('valid')), verdict.get('error')


def admission_copy(run, rec, task_dir, dest, pull=True):
    config = tomllib.loads((task_dir / 'task.toml').read_text(encoding='utf-8'))
    text = (task_dir / 'task.toml').read_text(encoding='utf-8')
    image = (config.get('environment') or {}).get('docker_image')
    pinned_image = image
    if image and '@sha256:' not in image:
        code, out, _ = docker(['image', 'inspect', '--format', '{{json .RepoDigests}}', image], 120)
        if code != 0 and not pull:
            return None, 'image not local (prepare-only does not pull): %s' % image
        if code != 0:
            ok, free = run.disk_ok()
            if not ok:
                return None, 'free space below floor before pulling %s: %s' % (image, free)
            code, _, err = docker(['pull', image], 3600)
            if code != 0:
                return None, 'pull failed: %s' % err.strip()[-300:]
            code, out, _ = docker(['image', 'inspect', '--format', '{{json .RepoDigests}}', image], 120)
        digests = json.loads(out.strip() or '[]') if code == 0 else []
        if not digests:
            return None, 'no repo digest for %s' % image
        pinned_image = digests[0]
        text = toml_set(text, 'environment', 'docker_image', pinned_image)
    text = toml_set(text, 'environment', 'network_mode', 'no-network')
    try:
        check = tomllib.loads(text)
    except ValueError as error:
        return None, 'edited task.toml does not parse: %s' % error
    env_table = check.get('environment') or {}
    if env_table.get('network_mode') != 'no-network' or (image and env_table.get('docker_image') != pinned_image):
        return None, 'edited task.toml lost a setting: %s' % {k: env_table.get(k) for k in ('docker_image',
                                                                                          'network_mode')}
    for section in ('agent', 'verifier'):
        if check.get(section) != config.get(section):
            return None, 'edited task.toml changed [%s]' % section
    if dest.exists():
        # a rerun after an error: reuse this run's own copy when it is the same and Harbor accepts it
        same = (dest / 'task.toml').exists() and (dest / 'task.toml').read_text(encoding='utf-8') == text
        valid, why = harbor_task_check(dest) if same else (False, 'task.toml differs')
        if not valid:
            return None, 'admission copy already exists and is not usable (%s): %s' % (why, dest.as_posix())
        return pinned_image, None
    dest.mkdir(parents=True)
    (dest / 'task.toml').write_text(text, encoding='utf-8')
    shutil.copyfile(task_dir / 'instruction.md', dest / 'instruction.md')
    for name in ('environment', 'tests', 'solution'):
        if (task_dir / name).exists():
            shutil.copytree(task_dir / name, dest / name, symlinks=True)
    valid, why = harbor_task_check(dest)
    if not valid:
        return None, 'Harbor does not accept the admission copy: %s' % why
    return pinned_image, None


ANSWER_PATHS = ('/tests', '/solution', '/oracle')
ANSWER_FOLDERS = ('/opt/lolbench/private',)      # may exist, must be empty
ANSWER_NAMES = ('solve.sh', '*.oracle.patch', 'solution.patch', 'eval_tests*.patch', 'f2p.txt', 'f2p_aug.txt')


def scan_script(workdir, commits=()):
    git = 'git -c safe.directory=* -C %s' % workdir
    parts = ['for p in %s; do [ -e "$p" ] && echo "path $p"; done' % ' '.join(ANSWER_PATHS),
             'for p in %s; do [ -n "$(ls -A "$p" 2>/dev/null)" ] && echo "path $p"; done' % ' '.join(ANSWER_FOLDERS),
             'find / -xdev \\( %s \\) -not -path "/proc/*" 2>/dev/null | head -5 | sed "s/^/file /"'
             % ' -o '.join("-name '%s'" % n for n in ANSWER_NAMES),
             'if [ -e "%s/.git" ]; then echo "git_commits $(%s rev-list --all --count 2>/dev/null)"; '
             'echo "git_tags $(%s tag 2>/dev/null | tail -3 | tr "\\n" " ")"; fi' % (workdir, git, git)]
    parts += ['%s cat-file -e %s 2>/dev/null && echo "commit %s"' % (git, c, c) for c in commits]
    return '; '.join(parts + ['true'])


def scan_image(image, workdir, commits=()):
    script = scan_script(workdir, commits)
    code, out, err = docker(['run', '--rm', '--network', 'none', '--user', 'root', '--entrypoint', 'sh', image, '-c',
                             script], 900)
    found = {'paths': [], 'files': [], 'commits': [], 'git_commits': None, 'git_tags': '', 'workdir': workdir}
    for line in out.splitlines():
        kind, _, rest = line.partition(' ')
        if kind == 'path':
            found['paths'].append(rest)
        elif kind == 'file':
            found['files'].append(rest)
        elif kind == 'commit':
            found['commits'].append(rest)
        elif kind == 'git_commits':
            found['git_commits'] = rest
        elif kind == 'git_tags':
            found['git_tags'] = rest.strip()
    found['exit'] = code
    if code != 0:
        found['error'] = err.strip()[-300:]
    return found


def image_local(image):
    return docker(['image', 'inspect', '--format', '{{.Id}}', image], 120)[0] == 0


# Docker Hub lets an address without a login make 100 manifest requests per hour (2026-12-11); wait it out.
PULL_LIMIT = re.compile(r'pull rate limit|toomanyrequests', re.I)
PULL_LIMIT_WAITS = (900,) * 5


def ensure_image(run, image, timeout=7200):
    """Pull a pinned image that is not local: (pulled by this call, error). An unpinned one was already pulled by
    admission_copy, which needs its digest. Refuses below the disk floor."""
    if image_local(image):
        return False, None
    ok, free = run.disk_ok()
    if not ok:
        return False, 'free space below floor before pulling %s: %s' % (image, free)
    started = time.time()
    for wait in PULL_LIMIT_WAITS + (0,):
        code, _, err = docker(['pull', '-q', image], timeout)
        if code == 0 or not wait or not PULL_LIMIT.search(err):
            break
        run.say('registry pull limit reached; trying %s again in %d s' % (image, wait))
        time.sleep(wait)
    if code != 0:
        return False, 'pull failed: %s' % err.strip()[-300:]
    run.say('pulled %s in %.0f s; free now %s' % (image, time.time() - started, run.disk_ok()[1]))
    return True, None


def base_state_ok(results):
    """The starting code, graded by the task's own verifier: reward 0, no fail-to-pass test passes and every
    pass-to-pass test does."""
    return all(r.get('reward') in (0, 0.0) and (r.get('rewards') or {}).get('f2p_pass_rate') in (0, 0.0)
               and ((r.get('rewards') or {}).get('p2p_pass_rate') or 0) >= 0.999 for r in results)


def own_cleanup(job_dir):
    """Remove the containers, networks and volumes of the trial folders under job_dir (Compose project label)."""
    removed = []
    for trial in (p for p in Path(job_dir).iterdir() if p.is_dir()) if Path(job_dir).exists() else []:
        project = re.sub(r'[^a-z0-9_-]', '', (trial.name + '__env').lower())
        for kind, ls_args, rm_args in (('container', ['ps', '-aq'], ['rm', '-f']),
                                       ('network', ['network', 'ls', '-q'], ['network', 'rm']),
                                       ('volume', ['volume', 'ls', '-q'], ['volume', 'rm', '-f'])):
            code, out, _ = docker(ls_args + ['--filter', 'label=com.docker.compose.project=%s' % project], 60)
            ids = out.split() if code == 0 else []
            if ids:
                docker(rm_args + ids, 120)
                removed.append('%s %d' % (kind, len(ids)))
    return removed


# Harbor's Docker environment honours network_mode = "no-network" only when its egress-control probe (a 30-second
# alpine container) succeeds; when the probe fails or times out, the run is refused with this message, never run
# online. That refusal is retried (PROBE_RETRIES times, 30 s apart) under a new job name.
PROBE_REFUSED = "network_mode='no-network' is not supported by"
PROBE_RETRIES = 2


def harbor_run(task_copy, jobs, name, agent, agent_mult, verifier_mult, backstop, verifier_env=()):
    for retry in range(PROBE_RETRIES + 1):
        result = harbor_run_once(task_copy, jobs, name, agent, agent_mult, verifier_mult, backstop, verifier_env)
        log = (jobs / ('%s.harbor.log' % result['job_name'])).read_text(encoding='utf-8', errors='replace')
        if result.get('trial_dir') or PROBE_REFUSED not in ' '.join(log.split()):
            break
        time.sleep(30)
    result['probe_retries'] = retry
    return result


def harbor_run_once(task_copy, jobs, name, agent, agent_mult, verifier_mult, backstop, verifier_env=()):
    base, k = name, 1
    while (jobs / name).exists() or (jobs / ('%s.harbor.log' % name)).exists():  # a rerun never reuses a job folder
        k += 1
        name = '%s-try%d' % (base, k)
    cmd = [harbor_io.harbor_path(), 'run', '-p', task_copy.as_posix(), '-a', agent, '-o', jobs.as_posix(),
           '--job-name', name, '-n', '1', '-y', '-q', '--agent-timeout-multiplier', '%.4f' % agent_mult,
           '--verifier-timeout-multiplier', '%.4f' % verifier_mult]
    for pair in verifier_env:
        cmd += ['--ve', pair]
    started = time.time()
    log = jobs / ('%s.harbor.log' % name)
    jobs.mkdir(parents=True, exist_ok=True)
    with open(log, 'w', encoding='utf-8') as out:
        out.write('command: %s\n' % ' '.join(cmd))
        out.flush()
        # Harbor and the Docker CLIs it starts get a console of their own (hidden, new process group), so a console
        # event in either console cannot stop the other side (12-02 05:31Z: a stray Ctrl+C ended this script).
        flags = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW) if sys.platform == 'win32' else 0
        env = dict(__import__('os').environ, PYTHONUTF8='1')
        if agent == PROBE_AGENT:
            env['PYTHONPATH'] = str(SCRIPTS)
        proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, creationflags=flags, env=env)
        try:
            code = proc.wait(timeout=backstop)
        except subprocess.TimeoutExpired:
            subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'], capture_output=True)
            code = 'backstop'
    result = harbor_io.parse_job(jobs / name)
    result['harbor_exit'] = code
    result['seconds'] = round(time.time() - started, 1)
    if code == 'backstop':
        result['cleanup'] = own_cleanup(jobs / name)
    result['job_name'] = name
    return {k: result.get(k) for k in ('reward', 'rewards', 'exception', 'harbor_exit', 'seconds', 'trial_dir',
                                       'cleanup', 'job_name')}


def probe_outcome(trial_dir):
    """The probe agent's verdict from TRIAL/agent/network-probe.txt: offline, online, none or missing."""
    path = Path(trial_dir or '') / 'agent' / 'network-probe.txt'
    if not trial_dir or not path.exists():
        return 'missing'
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        words = line.split()
        if len(words) >= 2 and words[0] == 'probe' and words[1] in ('offline', 'online', 'none'):
            return words[1]
    return 'missing'


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('static_jsonl')
    parser.add_argument('out_dir')
    parser.add_argument('--tasks', nargs='+', required=True)
    parser.add_argument('--repeat', type=int, default=1)
    parser.add_argument('--agent-multiplier', type=float, default=0.25)
    parser.add_argument('--verifier-multiplier', type=float, default=1.0)
    parser.add_argument('--floor-gib', type=float, default=200)
    parser.add_argument('--prepare-only', action='store_true',
                        help='build the admission copies only: no pull, no container, no Harbor run')
    parser.add_argument('--probe', action='store_true',
                        help='one more run per task with the network probe agent; online or missing fails the task')
    parser.add_argument('--own-folder', action='append', default=[],
                        help='name of a folder whose Harbor trials are ours (repeatable); with it the wait before '
                             'each task waits only for our own trials, and other trials run alongside')
    parser.add_argument('--oracle-ve', action='append', default=[], metavar='KEY=VALUE',
                        help='verifier setting for the oracle runs')
    parser.add_argument('--base-ve', action='append', default=[], metavar='KEY=VALUE',
                        help='verifier settings for the nop runs, so that they grade the starting code (repeatable)')
    parser.add_argument('--remove-pulled', action='store_true',
                        help='remove a task\'s image after the task is decided, when this run pulled it')
    parser.add_argument('--keep-image', action='append', default=[], metavar='TASK',
                        help='with --remove-pulled: keep this task\'s image (repeatable)')
    args = parser.parse_args(argv[1:])
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    run = Run(out, args.floor_gib)
    # A long unattended run: console Ctrl+C / Ctrl+Break are logged and ignored (stop it with taskkill).
    for signum in (signal.SIGINT, getattr(signal, 'SIGBREAK', None)):
        if signum is not None:
            signal.signal(signum, lambda s, _frame: run.say('ignored console signal %d (stop this run with taskkill)'
                                                            % s))
    static = [json.loads(line) for line in Path(args.static_jsonl).read_text(encoding='utf-8').splitlines() if line]
    by_key = {(r['source'], r['task']): r for r in static}
    wanted = []
    for spec in args.tasks:
        source, _, task = spec.partition(':')
        wanted += [r for r in static if r['source'] == source and (task == '*' or r['task'] == task)]
    done_path = out / ('admission-prepare.jsonl' if args.prepare_only else 'admission-dynamic.jsonl')
    done = {(r['source'], r['task']) for r in (json.loads(x) for x in done_path.read_text(encoding='utf-8')
                                                .splitlines() if x) if not r.get('error')} \
        if done_path.exists() else set()
    errors_in_a_row = 0
    run.say('admission dynamic %s; %d tasks selected, %d already done; repeat %d; multipliers agent %s verifier %s'
            % (Path(__file__).as_posix(), len(wanted), len(done & {(r['source'], r['task']) for r in wanted}),
               args.repeat, args.agent_multiplier, args.verifier_multiplier))
    for rec in wanted:
        key = (rec['source'], rec['task'])
        if key in done:
            continue
        ok, free = run.disk_ok()
        if not ok:
            run.say('stop: free space %s below floor %s GiB' % (free, args.floor_gib))
            return 3
        alongside = []
        for _ in range(0 if args.prepare_only else 30):
            blocking, alongside = blocking_containers(args.own_folder)
            if blocking == []:
                break
            time.sleep(60)
        else:
            if not args.prepare_only:
                run.say('stop: %s still running (or docker unreachable) for 30 min before %s'
                        % ('our own trials' if args.own_folder else 'containers', key))
                return 3
        if alongside:
            run.say('%s starts beside other trials: %s' % (key, ', '.join(alongside)))
        task_dir = Path(rec.get('task_dir') or '')
        slug = re.sub(r'[^A-Za-z0-9]+', '-', rec['source']).strip('-').lower()
        result = {'source': rec['source'], 'task': rec['task'], 'started': iso()}
        if args.own_folder:
            result['alongside'] = alongside
        if not (task_dir / 'task.toml').exists():
            result['error'] = 'task folder not found (rerun admission_static.py: records carry task_dir)'
        else:
            copy = out / 'tasks' / slug / rec['task']
            image, error = admission_copy(run, rec, task_dir, copy, pull=not args.prepare_only)
            if error:
                result['error'] = error
            elif args.prepare_only:
                result['image'] = image
                result['prepared'] = copy.as_posix()
            else:
                result['image'] = image
                cfg = tomllib.loads((task_dir / 'task.toml').read_text(encoding='utf-8'))
                port = (cfg.get('metadata') or {}).get('orgbench_port') or {}
                pulled, error = ensure_image(run, image) if image else (False, None)
                if error:
                    result['error'] = error
            if image and not error and not args.prepare_only:
                result['pulled'] = pulled
            if not error and not args.prepare_only:
                workdir = port.get('repository') or '/app'
                result['scan'] = scan_image(image, workdir, port.get('forbidden_commits') or ()) if image else {
                    'skipped': 'image built from Dockerfile'}
                agent_t = float((cfg.get('agent') or {}).get('timeout_sec') or 3600)
                verifier_t = float((cfg.get('verifier') or {}).get('timeout_sec') or 1800)
                backstop = agent_t * args.agent_multiplier + verifier_t * args.verifier_multiplier + 1800
                result['oracle'], result['nop'] = [], []
                for k in range(args.repeat):
                    for agent in ('oracle', 'nop'):
                        name = '%s-%s-%s-%d' % (slug, rec['task'], agent, k + 1)
                        result[agent].append(harbor_run(copy, out / 'jobs', name, agent, args.agent_multiplier,
                                                        args.verifier_multiplier, backstop,
                                                        args.base_ve if agent == 'nop' else args.oracle_ve))
                        last = result[agent][-1]
                        rates = {k: v for k, v in (last['rewards'] or {}).items() if k.endswith('_pass_rate')}
                        run.say('%s %s run %d: reward %s%s, exit %s, %s s' % (
                            key, agent, k + 1, last['reward'], ' %s' % rates if rates else '', last['harbor_exit'],
                            last['seconds']))
                probes = []
                if args.probe:
                    name = '%s-%s-probe' % (slug, rec['task'])
                    result['probe'] = harbor_run(copy, out / 'jobs', name, PROBE_AGENT, args.agent_multiplier,
                                                 args.verifier_multiplier, backstop)
                    result['probe']['outcome'] = probe_outcome(result['probe'].get('trial_dir'))
                    probes = [result['probe']]
                    run.say('%s probe: %s, reward %s, exit %s, %s s' % (key, result['probe']['outcome'],
                                                                        result['probe']['reward'],
                                                                        result['probe']['harbor_exit'],
                                                                        result['probe']['seconds']))
                scan = result['scan']
                runs = result['oracle'] + result['nop'] + probes
                not_started = [r for r in runs if not r.get('trial_dir')]
                if not_started:
                    result['error'] = 'Harbor started no trial in %d of %d runs (see jobs/*.harbor.log)' % (
                        len(not_started), len(runs))
                elif image and scan.get('exit') != 0:
                    result['error'] = 'image scan failed: %s' % scan.get('error')
                else:
                    result['oracle_full'] = all((r['reward'] or 0) >= 0.999 for r in result['oracle'])
                    result['nop_zero'] = all(r['reward'] in (0, 0.0) for r in result['nop'])
                    result['answer_absent'] = not any(scan.get(k) for k in ('paths', 'files', 'commits'))
                    result['pass'] = result['oracle_full'] and result['nop_zero'] and result['answer_absent']
                    if args.base_ve:
                        result['base_ok'] = base_state_ok(result['nop'])
                        result['pass'] = result['pass'] and result['base_ok']
                    if args.probe:
                        result['probe_ok'] = result['probe']['outcome'] in ('offline', 'none')
                        result['pass'] = result['pass'] and result['probe_ok']
        if result.get('error'):
            result['pass'] = None
        if args.remove_pulled and result.get('pulled') and rec['task'] not in args.keep_image:
            code, _, err = docker(['rmi', result['image']], 600)
            result['image_removed'] = code == 0 or err.strip()[-200:]
        result['finished'] = iso()
        with open(done_path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(result, ensure_ascii=False) + '\n')
        run.say('%s pass %s%s' % (key, result.get('pass'), ('; ' + result['error']) if result.get('error') else ''))
        setup_error = result.get('error') and not result['error'].startswith('image not local')
        errors_in_a_row = errors_in_a_row + 1 if setup_error else 0
        if errors_in_a_row >= 2:
            run.say('stop: two tasks in a row ended with an error (a broken setup, not broken tasks)')
            return 4
    run.say('admission dynamic done')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
