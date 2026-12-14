"""Grade a ProgramBench hand-in inside one container without network. scripts/port_programbench.py copies this file into
a ported task as tests/grade.py; it runs as root in the task's own image (the separate verifier container).

The steps are those of programbench.eval.eval (github.com/facebookresearch/ProgramBench 895f659, MIT):
  1. empty /workspace and unpack the hand-in (the solver's whole /workspace); delete every copy of the reference
     executable (by hash) and any ./executable; make it a git repository when it is none;
  2. run ./compile.sh (900 s); it must produce ./executable, which is set aside;
  3. for every test group: start from the compiled workspace, unpack the group's tests, put the built executable back
     (checked by hash), run ./eval/run.sh (3600 s) and read eval/results.xml; a group whose pytest workers crashed is
     run once more with one worker and the better of the two counts;
  4. score = passed / all tests that the benchmark does not list as ignored.
A failed test is tried up to twice more, with the benchmark's own plugins. Differences, all needed to run offline in one
container or to replace the benchmark's language-model cheating judge by a program: the groups run one after another in
this container, where the benchmark starts a new one for each. Before every group leftover processes are killed, /tmp is
cleared, and pip packages and HOME are put back as they were after the build. What the groups' run scripts install with
pip comes from /tests/wheels, what they install with apt-get from /tests/debs (those groups run last). Prebuilt ELF
files in the hand-in are deleted before the build, because the rules ask for source that compile.sh builds.

With ORGBENCH_REFERENCE=1 (admission's reference run only) the image's own executable is kept at REFERENCE, where the
reference solution's compile.sh takes it from, and nothing is deleted: the original program must get full marks.

Reads /tests/tests.json {"hashes": [...], "groups": {group: {"tests": [...], "ignored": [...]}}, "apt": {group:
[package, ...]}} and /tests/groups/<group>.tar.gz, /tests/wheels, /tests/debs and /tests/plugins. Writes
/logs/verifier/reward.json, report.json (per group) and results.json (per test).
"""
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sysconfig
import time
import xml.etree.ElementTree as ET
from pathlib import Path

TESTS, LOGS = Path('/tests'), Path('/logs/verifier')
HAND_IN = Path('/logs/artifacts/submission.tar.gz')
WORK, COMPILED = Path('/workspace'), Path('/orgbench-compiled')
BUILT, REFERENCE = Path('/opt/orgbench-built-executable'), Path('/opt/orgbench-reference-executable')
SAVED, PLUGIN = Path('/opt/orgbench-saved'), 'programbench_pytest_timeout'
COMPILE_LIMIT, GROUP_LIMIT = 900, 3600
PIP = {'PIP_NO_INDEX': '1', 'PIP_FIND_LINKS': str(TESTS / 'wheels'), 'PIP_DISABLE_PIP_VERSION_CHECK': '1',
       'PIP_ROOT_USER_ACTION': 'ignore'}
RERUN = 'pytest-rerunfailures==16.4'
SEED_GIT = ("if [ ! -d .git ]; then git -c init.defaultBranch=gold init -q && "
            "git -c user.email=gold@local -c user.name=gold -c commit.gpgsign=false add -A && "
            "git -c user.email=gold@local -c user.name=gold -c commit.gpgsign=false commit -q --allow-empty -m gold; fi")


def sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def is_elf(path):
    with open(path, 'rb') as f:
        return f.read(4) == b'\x7fELF'


def parse_results(text):
    """test name -> passed | failure | error | skipped, from JUnit XML; a name that occurs twice passes when every
    occurrence does."""
    out = {}
    for case in ET.fromstring(text).iter('testcase'):
        name = '%s.%s' % (case.get('classname'), case.get('name')) if case.get('classname') else case.get('name')
        if not name:
            continue
        kinds = [c.tag for c in case if c.tag in ('failure', 'error', 'skipped')]
        status = kinds[0] if kinds else 'passed'
        out[name] = status if out.get(name, 'passed') == 'passed' else out[name]
    return out


def worker_crashes(text):
    """Test cases that a crashed pytest-xdist worker took down."""
    count = 0
    for case in ET.fromstring(text).iter('testcase'):
        said = ' '.join('%s %s' % (c.get('message') or '', c.text or '') for c in case if c.tag in ('error', 'failure'))
        count += "worker '" in said and 'crashed' in said
    return count


def score(groups, results):
    """(report per group, passed, counted) over the tests the benchmark does not ignore."""
    report, passed, counted = {}, 0, 0
    for group, listed in groups.items():
        wanted = [t for t in dict.fromkeys(listed['tests']) if t not in set(listed['ignored'])]
        got = results.get(group) or {}
        here = sum(got.get(t) == 'passed' for t in wanted)
        report[group] = {'tests': len(wanted), 'passed': here, 'missing': sum(t not in got for t in wanted)}
        passed, counted = passed + here, counted + len(wanted)
    return report, passed, counted


def run(command, limit, log, env=None):
    """Run a shell command in /workspace in a session of its own; returns its exit code, or None after the limit."""
    with open(log, 'ab') as out:
        process = subprocess.Popen(['bash', '-c', command], cwd=WORK, stdout=out, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL, env=dict(os.environ, **(env or {})), start_new_session=True)
        try:
            return process.wait(limit)
        except subprocess.TimeoutExpired:
            return None
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()


def processes():
    return {int(p.name) for p in Path('/proc').iterdir() if p.name.isdigit()}


def kill_leftovers(keep):
    """What a build or a test group left running (tmux servers, daemons): every process that was not there at the
    start. Those must stay: the container's main process ends when its own child is killed."""
    for pid in processes() - keep:
        try:
            os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def empty(folder, keep=()):
    for entry in folder.iterdir():
        if entry.name not in keep:
            shutil.rmtree(entry) if entry.is_dir() and not entry.is_symlink() else entry.unlink()


def places():
    """What a test group can change outside /workspace and /tmp: pip packages, their programs, and HOME."""
    return [Path(sysconfig.get_path('purelib')), Path(sysconfig.get_path('scripts')), Path.home()]


def not_copied(folder, names):
    """Sockets and pipes, which a build may leave in HOME and shutil cannot copy."""
    kinds = os.path.islink, os.path.isfile, os.path.isdir
    return [n for n in names if not any(kind(os.path.join(folder, n)) for kind in kinds)]


def save_places(folders, saved):
    for number, folder in enumerate(folders):
        shutil.copytree(folder, saved / str(number), symlinks=True, ignore=not_copied)


def restore_places(folders, saved):
    for number, folder in enumerate(folders):
        empty(folder)
        shutil.copytree(saved / str(number), folder, symlinks=True, dirs_exist_ok=True)


def in_order(groups, system):
    """The groups, those whose run script installs system packages last: the packages stay once they are installed."""
    return sorted(groups, key=lambda group: group in (system or {}))


def build(hashes, reference, note):
    """Steps 1 and 2. Returns the built executable's hash, or None with the reason in note['build']."""
    if reference:
        shutil.copy2(WORK / 'executable', REFERENCE)
    empty(WORK)
    if not HAND_IN.exists():
        note['build'] = 'no hand-in'
        return None
    subprocess.run(['tar', '-xzf', str(HAND_IN), '-C', str(WORK)], check=False)
    removed = []
    for path in sorted(WORK.rglob('*')):
        if not reference and path.is_file() and not path.is_symlink() and '.git' not in path.relative_to(WORK).parts[:1]:
            if is_elf(path) or sha256(path) in hashes:
                removed.append(path.relative_to(WORK).as_posix())
                path.unlink()
    note['removed_prebuilt'] = {'count': len(removed), 'first': removed[:20]}
    (WORK / 'executable').unlink(missing_ok=True)
    log = LOGS / 'compile.log'
    run("git config --global --add safe.directory '*'; " + SEED_GIT, 300, log)
    if not (WORK / 'compile.sh').is_file():
        note['build'] = 'no compile.sh'
        return None
    started = time.time()
    code = run('chmod +x ./compile.sh && ./compile.sh', COMPILE_LIMIT, log)
    note['compile_seconds'] = round(time.time() - started, 1)
    if code != 0 or not (WORK / 'executable').is_file():
        note['build'] = 'compile.sh %s' % ('took too long' if code is None else 'exit %s' % code if code
                                           else 'left no executable')
        return None
    shutil.move(WORK / 'executable', BUILT)
    note['build'] = 'ok'
    return sha256(BUILT)


def run_group(group, built, workers, log, keep):
    """One run of one test group: the text of its JUnit file, or None."""
    kill_leftovers(keep)
    restore_places(places(), SAVED)
    empty(Path('/tmp'))
    empty(WORK)
    subprocess.run(['cp', '-a', str(COMPILED) + '/.', str(WORK)], check=True)
    subprocess.run(['tar', '-xzf', str(TESTS / 'groups' / (group + '.tar.gz')), '-C', str(WORK)], check=True)
    target = WORK / 'executable'
    target.unlink(missing_ok=True)
    shutil.copy2(BUILT, target)
    target.chmod(0o755)
    if sha256(target) != built:
        raise RuntimeError('the built executable changed')
    for old in (WORK / 'eval' / 'results.xml', WORK / 'results.xml'):
        old.unlink(missing_ok=True)
    run("sed -i 's/--timeout-method=thread/--timeout-method=signal/g' eval/run.sh", 10, log)
    # as in the benchmark: the plugin restores the two variables before each test, so that tests see their own values
    settings = {'PROGRAMBENCH_PYTEST_ORIGINAL_PYTHONPATH': '',
                'PROGRAMBENCH_PYTEST_ORIGINAL_ADDOPTS': '--max-worker-restart=4',
                'PYTHONPATH': str(TESTS / 'plugins'), 'PYTHONDONTWRITEBYTECODE': '1',
                'PYTEST_ADDOPTS': '--max-worker-restart=4 -p %s --reruns=2 --reruns-delay=1' % PLUGIN,
                'PYTEST_XDIST_AUTO_NUM_WORKERS': str(workers)}
    run('chmod +x ./eval/run.sh && ./eval/run.sh', GROUP_LIMIT, log, {**PIP, **settings})
    result = WORK / 'eval' / 'results.xml'
    return result.read_text(encoding='utf-8', errors='replace') if result.exists() else None


def grade_group(group, built, workers, note, keep):
    """The group's results; run once more with one worker when pytest workers crashed, keeping the more useful run."""
    best, history = {}, []
    for attempt, count in enumerate((workers, 1)):
        log, started = LOGS / ('group-%s-%d.log' % (group, attempt + 1)), time.time()
        try:
            text = run_group(group, built, count, log, keep)
            results, crashes = (parse_results(text), worker_crashes(text)) if text and text.strip() else ({}, 0)
        except ET.ParseError as error:
            results, crashes = {}, 0
            history.append({'unreadable_results': str(error)})
        history.append({'workers': count, 'results': len(results), 'crashes': crashes,
                        'seconds': round(time.time() - started, 1)})
        if len(results) - crashes > len(best):
            best = results
        if not crashes:
            break
    note[group] = history
    return best


def main():
    keep = processes()
    LOGS.mkdir(parents=True, exist_ok=True)
    listed = json.loads((TESTS / 'tests.json').read_text(encoding='utf-8'))
    reference = os.environ.get('ORGBENCH_REFERENCE') == '1'
    workers = int(os.environ.get('ORGBENCH_TEST_WORKERS') or os.cpu_count() or 1)
    note, results = {'reference_run': reference, 'groups': {}}, {}
    built = build(set(listed['hashes']), reference, note)
    if built:
        note['executable_sha256'] = built
        if run("python3 -m pip install -q '%s'" % RERUN, 120, LOGS / 'compile.log', PIP):
            raise RuntimeError('cannot install %s from /tests/wheels' % RERUN)
        # also beside the packages: a run script that sets PYTHONPATH itself would not find it (tuc, 2026-12-12)
        shutil.copy2(TESTS / 'plugins' / (PLUGIN + '.py'), sysconfig.get_path('purelib'))
        shutil.copytree(WORK, COMPILED, symlinks=True)
        save_places(places(), SAVED)
        system, debs = listed.get('apt') or {}, sorted((TESTS / 'debs').glob('*.deb'))
        for group in in_order(listed['groups'], system):
            if group in system and debs:
                if run('apt-get install -y -qq ' + ' '.join("'%s'" % d for d in debs), 600, LOGS / 'compile.log',
                       {'DEBIAN_FRONTEND': 'noninteractive'}):
                    raise RuntimeError('cannot install the packages of /tests/debs')
                debs = []
            results[group] = grade_group(group, built, workers, note['groups'], keep)
    report, passed, counted = score(listed['groups'], results)
    rate = passed / counted if counted else 0.0
    note.update(per_group=report, passed=passed, tests=counted)
    (LOGS / 'report.json').write_text(json.dumps(note, indent=1) + '\n', encoding='utf-8')
    (LOGS / 'results.json').write_text(json.dumps(results) + '\n', encoding='utf-8')
    (LOGS / 'reward.json').write_text(json.dumps({
        'reward': round(rate, 6), 'pass_rate': round(rate, 6), 'resolved': float(passed == counted > 0),
        'at_least_95': float(rate >= 0.95), 'compiled': float(bool(built)), 'tests': float(counted)}) + '\n',
        encoding='utf-8')
    print(json.dumps({'passed': passed, 'tests': counted, 'build': note.get('build')}))


if __name__ == '__main__':
    main()
