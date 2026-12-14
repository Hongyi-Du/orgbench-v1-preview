"""Port SWE-Marathon tasks (arXiv 2606.07682, github.com/abundant-ai/swe-marathon, Apache-2.0) into OrgBench: rebuild a
whole software system. They are Harbor tasks already; the port changes how they run, not what the tests check:

  image       built once from the task's Dockerfile and kept under a tag that names the content of environment/, so that
              every arm of a comparison starts from the same image and no attempt waits for a build;
  repository  the images carry none. The start state becomes the first commit of a new repository in the work folder:
              the members can use it, and snapshots are taken against it. Build folders are listed in .git/info/exclude,
              so no file is added to the work folder;
  time        the limit of our runs (--minutes) takes the place of the benchmark's five to ten hours in the one sentence
              of the statement that gives it and in /app/timer.sh, which that sentence points to;
  machine     --cpus cores instead of four and at least --memory-mb of memory, because several members build at the same
              time (16 GB are too little for two builds of the Kubernetes workspace); the single member of a comparison
              gets the same;
  network     off. Only ruby-rust-port keeps its allowlist of crate registries: its team picks its own crates;
  grader      unchanged, as tests/upstream_test.sh. After it tests/orgbench_reward.py reports the share of the tests that
              pass (the grader's own partial_score) beside the reward for passing all of them.

Clone the benchmark with core.autocrlf=false: with Windows line endings the Dockerfiles' shell scripts fail.

Usage: python -I -S -B -X utf8 scripts/port_swe_marathon.py TASKS_DIR OUT_DIR --tasks NAME [NAME ...] [--minutes 60]
       [--cpus 8] [--memory-mb 32768] [--floor-gib 160]
       python -I -S -B -X utf8 scripts/port_swe_marathon.py TASKS_DIR OUT_DIR --tasks NAME [NAME ...] --tests-from JOBS_DIR
Writes OUT_DIR/<task>/ and OUT_DIR/ported.jsonl (the format admission_dynamic.py reads). With --tests-from, the names of
all tests that the reference solution passed there are written to tests/tests.json, for scripts/program_parts.py.
"""
import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
import tomllib
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import admission_dynamic as admission  # noqa: E402  (docker, the disk floor, Harbor's task check)

SOURCE = 'SWE-Marathon'
EXCLUDED = ('target/', 'node_modules/', '.next/', '.vite/', 'test-results/', 'playwright-report/', '.timer_start')
LIMIT = re.compile(r'You have (\d+) hours\.')
TEST_SH = '''#!/usr/bin/env bash
# Added by OrgBench (scripts/port_swe_marathon.py): the task's own grader, then the share of the tests that pass.
bash /tests/upstream_test.sh "$@"
code=$?
python3 /tests/orgbench_reward.py
exit $code
'''


def content_hash(folder):
    """One hash over the names and bytes of all files in a folder."""
    digest = hashlib.sha256()
    for path in sorted(p for p in folder.rglob('*') if p.is_file()):
        data = path.read_bytes()
        digest.update(('%s\0%d\0' % (path.relative_to(folder).as_posix(), len(data))).encode('utf-8'))
        digest.update(data)
    return digest.hexdigest()


def work_folder(dockerfile):
    return re.findall(r'(?m)^WORKDIR[ \t]+(\S+)', dockerfile)[-1]


def start_dockerfile(base, workdir, minutes):
    """The layer on top of the task's image: our time limit, and the start state as a first commit."""
    git = 'git -c user.name=start -c user.email=start@localhost'
    return '\n'.join([
        'FROM %s' % base,
        "RUN sed -i 's/^TIMEOUT_SEC=[0-9]*$/TIMEOUT_SEC=%d/' /app/timer.sh && grep -qx TIMEOUT_SEC=%d /app/timer.sh" % (
            minutes * 60, minutes * 60),
        "RUN cd %s && git init -q -b main . && printf '%%s\\n' %s >> .git/info/exclude && %s add -A && %s commit -q -m 'Start state'"
        % (workdir, ' '.join(EXCLUDED), git, git), ''])


def statement(text, minutes):
    """The statement with our time limit. A statement without exactly one such sentence is refused."""
    if len(LIMIT.findall(text)) != 1:
        raise ValueError('the statement does not give its time limit once')
    return LIMIT.sub('You have %d minutes.' % minutes, text)


def task_toml(text, image, workdir, cpus, memory, minutes, revision):
    """task.toml with our image, work folder, cores, memory and network, and where the task comes from."""
    config = tomllib.loads(text)
    text = admission.toml_set(text, 'environment', 'docker_image', image)
    text = admission.toml_set(text, 'environment', 'workdir', workdir)
    text = admission.toml_set(text, 'environment', 'network_mode', 'no-network')
    for phase in ('agent', 'verifier'):
        if not (config.get(phase) or {}).get('allowed_hosts'):
            text = admission.toml_set(text, phase, 'network_mode', 'no-network')
    for key, value in (('cpus', cpus), ('memory_mb', max(memory, config['environment']['memory_mb']))):
        text, changed = re.subn(r'(?m)^%s = \d+$' % key, '%s = %d' % (key, value), text)
        if changed != 1:
            raise ValueError('task.toml gives %s %d times' % (key, changed))
    text = text.rstrip('\n') + '\n\n' + '\n'.join([
        '[metadata.orgbench_port]', 'source = "github.com/abundant-ai/swe-marathon"', 'revision = "%s"' % revision,
        'repository = "%s"' % workdir, 'time_limit_minutes = %d' % minutes, 'forbidden_commits = []', ''])
    got = tomllib.loads(text)
    if (got['environment']['docker_image'], got['environment']['cpus']) != (image, cpus):
        raise ValueError('the edited task.toml lost a setting')
    return text


def build(run, tag, folder):
    """Build an image unless it is there; the error, or None."""
    if admission.image_local(tag):
        return None
    ok, free = run.disk_ok()
    if not ok:
        return 'free space below the floor before building %s: %s' % (tag, free)
    run.say('building %s' % tag)
    code, _, err = admission.docker(['build', '-q', '-t', tag, str(folder)], 7200)
    return None if code == 0 else 'the build failed: %s' % err.strip()[-600:]


def port_task(run, source, dest, revision, minutes, cpus, memory):
    dockerfile = (source / 'environment' / 'Dockerfile').read_text(encoding='utf-8')
    workdir = work_folder(dockerfile)
    name = 'orgbench/swe-marathon-%s' % source.name
    base = '%s:build-%s' % (name, content_hash(source / 'environment')[:12])
    layer = start_dockerfile(base, workdir, minutes)
    image = '%s:%s' % (name, hashlib.sha256(layer.encode('utf-8')).hexdigest()[:12])
    error = build(run, base, source / 'environment')
    if not error:
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / 'Dockerfile').write_text(layer, encoding='utf-8', newline='\n')
            error = build(run, image, folder)
    if error:
        raise ValueError(error)
    toml = task_toml((source / 'task.toml').read_text(encoding='utf-8'), image, workdir, cpus, memory, minutes, revision)
    text = statement((source / 'instruction.md').read_text(encoding='utf-8'), minutes)
    shutil.copytree(source, dest)
    write = lambda path, content: (dest / path).write_text(content, encoding='utf-8', newline='\n')
    write('task.toml', toml)
    write('instruction.md', text)
    (dest / 'tests' / 'test.sh').rename(dest / 'tests' / 'upstream_test.sh')
    write('tests/test.sh', TEST_SH)
    shutil.copyfile(SCRIPTS / 'swe_marathon_reward.py', dest / 'tests' / 'orgbench_reward.py')
    valid, why = admission.harbor_task_check(dest)
    if not valid:
        raise ValueError('Harbor does not accept the ported task: %s' % why)
    return {'repository': workdir, 'image': image, 'minutes': minutes}


def test_names(verifier, tests):
    """group -> names of the tests that the reference solution passed, from the grader's logs: cargo's output, pytest's
    reports, or the list that the browser tests are chosen by."""
    out = {}
    if (verifier / 'test_output.log').exists():
        group = None
        for line in (verifier / 'test_output.log').read_text(encoding='utf-8', errors='replace').splitlines():
            running = re.match(r'\s+Running (\S+(?: \S+)?) \(', line)
            if running:
                group = re.sub(r'(?:/main)?\.rs$', '', running.group(1).split('/', 1)[1]) if running.group(1).startswith('tests/') else None
            passed = re.match(r'test (\S+) \.\.\. ok', line)
            # kubectl's test programs compile unit tests of src/ in; its grader does not count them
            if passed and group and '::tests::' not in passed.group(1):
                out.setdefault(group, []).append('%s::%s' % (group, passed.group(1)))
    elif list(verifier.glob('*_ctrf.json')):
        for path in sorted(verifier.glob('*_ctrf.json')):
            rows = json.loads(path.read_text(encoding='utf-8'))['results']['tests']
            out[path.name[:-len('_ctrf.json')]] = [r['name'] for r in rows if r['status'] == 'passed']
    elif (tests / 'filter.json').exists():
        for group, names in json.loads((tests / 'filter.json').read_text(encoding='utf-8')).items():
            flat = [n for part in names.values() for n in part] if isinstance(names, dict) else names
            out[group] = ['%s: %s' % (group, n) for n in flat]
    return {g: sorted(set(names)) for g, names in out.items()}


def write_tests(dest, jobs):
    found = sorted(jobs.glob('*-%s-oracle-*/%s__*/verifier' % (dest.name, dest.name)))
    groups = test_names(found[-1], dest / 'tests') if found else {}
    if not groups:
        raise ValueError('no test names of the reference run in %s' % jobs)
    (dest / 'tests' / 'tests.json').write_text(json.dumps(
        {'groups': {g: {'tests': names, 'ignored': []} for g, names in groups.items()}}, indent=0) + '\n', encoding='utf-8')
    return sum(map(len, groups.values())), len(groups)


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('tasks_dir', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--tasks', nargs='+', required=True)
    parser.add_argument('--minutes', type=int, default=60)
    parser.add_argument('--cpus', type=int, default=8)
    parser.add_argument('--memory-mb', type=int, default=32768)
    parser.add_argument('--floor-gib', type=float, default=160)
    parser.add_argument('--tests-from', type=Path)
    args = parser.parse_args(argv[1:])
    args.out.mkdir(parents=True, exist_ok=True)
    run, failed = admission.Run(args.out, args.floor_gib), 0
    for name in args.tasks:
        dest = args.out / name
        try:
            if args.tests_from:
                print(name, '%d tests in %d groups' % write_tests(dest, args.tests_from), flush=True)
                continue
            if (dest / 'task.toml').exists():
                print(name, 'already ported')
                continue
            revision = (args.tasks_dir.parent / '.git' / 'HEAD').read_text(encoding='utf-8').strip()
            if revision.startswith('ref: '):
                revision = (args.tasks_dir.parent / '.git' / revision[5:]).read_text(encoding='utf-8').strip()
            record = {'source': SOURCE, 'task': name, 'task_dir': dest.as_posix(), 'ported_from': name,
                      **port_task(run, args.tasks_dir / name, dest, revision, args.minutes, args.cpus, args.memory_mb)}
            with open(args.out / 'ported.jsonl', 'a', encoding='utf-8') as log:
                log.write(json.dumps(record) + '\n')
            print(name, record['image'], flush=True)
        except (ValueError, KeyError, OSError) as error:
            failed += 1
            print(name, '%s: %s' % (type(error).__name__, error), flush=True)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
