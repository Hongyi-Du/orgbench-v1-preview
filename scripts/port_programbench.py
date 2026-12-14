"""Port ProgramBench tasks (arXiv 2605.03546, github.com/facebookresearch/ProgramBench, MIT) into OrgBench's Harbor
layout: rebuild a command-line program from its executable and its documentation, graded by hidden tests that only run
the program. Porting changes how a task runs, not what the tests check, and gives the solver one thing more (the second
copy below):

  image        the benchmark's own solving image (tag task_cleanroom_v6, which its grader uses too), pinned by digest;
  statement    the benchmark's published prompt (mini-swe-agent's programbench.yaml) without the parts about that
               agent's command format, plus two paragraphs: the second copy below and what is collected at the end;
  second copy  compile.sh must write its result to ./executable, the place of the reference executable, which the
               solver can run but not read or copy. A build there destroys the reference for good (our first trial
               member lost it after two minutes), and in a team one member's build takes it from everybody. So the
               environment keeps the same file at /opt/reference/executable as well, and the statement says so. The
               grader's container has no such copy;
  network      off for the solver and for the grader;
  hand-in      a collect hook packs the solver's whole /workspace, as the benchmark does;
  grader       scripts/programbench_grade.py, the benchmark's evaluation steps in one offline container; the tests it
               lists as ignored are left out of the score, as in the benchmark. The Python and system packages that
               the tests' run scripts install from the network are downloaded while porting (tests/wheels, tests/debs)
               and tried offline; what the image already has stays in the image's version;
  solution/    there is none: the benchmark publishes no source. solve.sh only serves the admission check: with
               ORGBENCH_REFERENCE=1 the grader lets it hand in the original executable, which must get full marks.

The test archives are downloaded from huggingface.co/datasets/programbench/ProgramBench-Tests at a fixed revision.

Usage: python -I -S -B -X utf8 scripts/port_programbench.py REPOSITORY PROMPT.yaml OUT_DIR --tests-revision SHA
       --tasks INSTANCE [INSTANCE ...] [--cpus 8] [--memory-mb 16384] [--refresh]
With --refresh, tasks ported before get their statement, environment and grader written again; tests stay.
Writes OUT_DIR/<task>/ and OUT_DIR/ported.jsonl (the format admission_dynamic.py reads).
"""
import argparse
import json
import re
import shutil
import sys
import tarfile
import time
import tomllib
import urllib.request
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import admission_dynamic as admission  # noqa: E402  (image digests and Harbor's task check)

SOURCE, TAG = 'ProgramBench', 'task_cleanroom_v6'
TESTS_URL = 'https://huggingface.co/datasets/programbench/ProgramBench-Tests/resolve/%s/%s/%s'
HAND_IN = '/logs/artifacts/submission.tar.gz'
PIP_VALUES = ('-i', '--index-url', '--extra-index-url', '-f', '--find-links', '-c', '--constraint', '--retries', '--timeout',
              '-t', '--target', '--prefix', '--root', '--cache-dir', '--trusted-host')       # options with a value of their own
# what the image's authors installed with pip, not what the system brought
INSTALLED = ('import subprocess, sys, sysconfig; sys.exit(subprocess.call([sys.executable, "-m", "pip", "list", '
             '"--format=freeze", "--disable-pip-version-check", "--path", sysconfig.get_paths()["purelib"]]))')
RERUN = 'pytest-rerunfailures==16.4'        # the version the benchmark's grader pins
SECOND_COPY = '/opt/reference/executable'
COLLECTED = """
## A second copy of the reference executable

`./compile.sh` writes its result to `./executable`, the place of the reference executable. The same reference executable
therefore also stands at `%s`, where a build does not replace it. All rules above apply to it as well.

## What is handed in

The submission is everything in `/workspace` when the work ends, without `./executable`. It is unpacked in a fresh
container without internet access, prebuilt binaries in it are deleted, `./compile.sh` is run as root, and hidden tests
run the `./executable` that it produces. Each test that passes counts equally.
""" % SECOND_COPY
# runs when the container has started, before anybody works in it
KEEP_COPY = """    post_start:
      - command: ["install", "-D", "-m", "0111", "/workspace/executable", "%s"]
        user: root
""" % SECOND_COPY


def short_name(instance, instances):
    """The project's name, with its owner in front when two instances share it."""
    project = lambda x: x.split('__', 1)[1].rsplit('.', 1)[0].lower()
    name = project(instance)
    return name if sum(project(x) == name for x in instances) == 1 else '%s-%s' % (instance.split('__')[0], name)


def block(text, key):
    """The literal block `key: |` of a YAML text, without its indentation."""
    m = re.search(r'^( *)%s: \|\n((?:\1 +.*\n|\s*\n)+)' % re.escape(key), text, re.M)
    if not m:
        raise ValueError('no %s in the prompt file' % key)
    lines = m.group(2).rstrip('\n').split('\n')
    indent = min(len(x) - len(x.lstrip()) for x in lines if x.strip())
    return '\n'.join(x[indent:] for x in lines).strip('\n')


def statement(prompt):
    """The benchmark's prompt as a task statement: the rules, the task and the recommended workflow."""
    rules = block(prompt, 'system_template')
    opening = 'You are a helpful assistant that can interact with a computer.\n'
    task, cut, _ = block(prompt, 'instance_template').partition('## Command Execution Rules')
    if not rules.startswith(opening) or not cut or '## Recommended Workflow' not in task or '{{' in rules + task:
        raise ValueError('the prompt file does not have the expected form')
    rules = rules[len(opening):].replace('<RULES>\n', '').replace('\n</RULES>', '').strip('\n')
    return (rules + '\n\n' + task.strip('\n') + '\n' + COLLECTED).replace('See the full rules in the system prompt above.',
                                                                         'See the full rules above.')


def test_list(tests):
    """tests.json of the benchmark -> {group: tests and ignored tests}, without the groups it ignores."""
    out = {}
    for group, info in tests['branches'].items():
        if not info.get('ignored'):
            out[group] = {'tests': info.get('tests') or [], 'ignored': [x['name'] for x in info.get('ignored_tests') or []]}
    return out


def yaml_value(text, key):
    m = re.search(r'^%s: *(.+)$' % re.escape(key), text, re.M)
    return m.group(1).strip() if m else ''


def task_toml(name, instance, about, image, revisions, counted, cpus, memory):
    environment = ('docker_image = "%s"\nnetwork_mode = "no-network"\nos = "linux"\ncpus = %d\nmemory_mb = %d\n'
                   'storage_mb = 20480\n' % (image, cpus, memory))
    return '\n'.join([
        'schema_version = "1.3"\n',
        '[task]', 'name = "programbench/%s"' % name,
        'description = "Rebuild %s from its executable and documentation."' % about['repository'],
        'authors = [{ name = "ProgramBench authors" }]', 'keywords = ["programbench", "coding-agent"]\n',
        '[metadata]', 'instance_id = "%s"' % instance, 'repo = "%s"' % about['repository'],
        'commit = "%s"' % about['commit'], 'language = "%s"' % about['language'],
        'difficulty = "%s"' % about['difficulty'], 'tests = %d\n' % counted,
        '[environment]', 'workdir = "/workspace"', 'build_timeout_sec = 3600.0', environment,
        '[agent]', 'timeout_sec = 21600.0', 'user = "agent"', 'network_mode = "no-network"\n',
        '[verifier]', 'timeout_sec = 14400.0', 'user = "root"', 'environment_mode = "separate"',
        'network_mode = "no-network"\n',
        '[verifier.env]', 'ORGBENCH_TEST_WORKERS = "%d"\n' % cpus,
        '[verifier.environment]', environment,
        '[[verifier.collect]]',
        'command = "tar --warning=no-file-changed -czf %s --exclude=./executable -C /workspace . || [ $? -eq 1 ]"' % HAND_IN,
        'timeout_sec = 900.0', 'user = "root"\n',          # root: a solver may have moved the unreadable reference
        '[metadata.orgbench_port]', 'source = "github.com/facebookresearch/ProgramBench"',
        'revision = "%s"' % revisions[0], 'tests_revision = "%s"' % revisions[1], 'repository = "/workspace"',
        'forbidden_commits = []', ''])


def run_scripts(folder):
    """group -> (the text of its eval/run.sh and of the shell scripts beside it that run.sh names, {file name: text} of
    those scripts and of the requirement files)"""
    out = {}
    for path in sorted(folder.glob('*.tar.gz')):
        with tarfile.open(path) as archive:
            texts = {m.name.removeprefix('./'): archive.extractfile(m).read().decode('utf-8', 'replace') for m in archive
                     if m.isfile() and re.fullmatch(r'(\./)?(eval/)?([\w.-]+\.sh|[\w.-]*requirements[\w.-]*\.txt)', m.name)}
            if 'eval/run.sh' not in texts:
                raise ValueError('group %s has no eval/run.sh' % path.name)
            # run.sh changes into eval/, so a file there wins over one of the same name above it
            files = {Path(name).name: text for name, text in sorted(texts.items(), key=lambda x: x[0].startswith('eval/'))}
            script = texts['eval/run.sh']
            called = [text for name, text in files.items() if name.endswith('.sh') and name != 'run.sh' and name in script]
            out[path.name[:-len('.tar.gz')]] = ('\n'.join([script, *called]), files)
    return out


def commands(script):
    """A run script without comments and without what it only prints, continued lines joined."""
    script = re.sub(r'\\\n', ' ', script)
    script = re.sub(r'(?m)(?:^[ \t]*#|[ \t]#[ \t])[^\n]*', '', script)
    return re.sub(r'\b(?:echo|printf)[ \t]+(?:-\w+[ \t]+)*(?:"[^"\n]*"|\'[^\'\n]*\')', '', script)


def install_lines(script, tool):
    """The words after `install` of every `<tool> [options] install ...` command, without redirections."""
    for rest in re.findall(r'\b%s(?:[ \t]+-{1,2}[\w-]+(?:=\S+)?)*[ \t]+install[ \t]+([^\n|&;]+)' % tool, commands(script)):
        bare = re.sub(r'(?<![\w"\'\]])\d?>>?[ \t]*\S*|>>?/\S*', ' ', rest)      # not the > of "pytest>=7"
        yield [w.strip('"\'(){}') for w in bare.split()], rest.strip()


def pip_packages(script, files=None):
    """The packages that each `pip install` line of a run script names, with the entries of `-r FILE`."""
    lines = []
    for words, rest in install_lines(script, 'pip3?'):
        wanted = []
        while words:
            word = words.pop(0)
            if word in ('-r', '--requirement'):
                text = (files or {}).get(Path(words.pop(0)).name)
                if text is None:
                    raise ValueError('a run script installs from a file that is not there: pip install %s' % rest)
                wanted += [x.split('#')[0].strip() for x in text.splitlines() if re.match(r'\s*[A-Za-z0-9]', x)]
            elif word in PIP_VALUES:
                words = words[1:]
            elif word and not word.startswith('-'):
                wanted.append(word)
        if any(w == '.' or '/' in w for w in wanted):
            raise ValueError('a run script installs from a path: pip install %s' % rest)
        if wanted:
            lines.append(wanted)
    return lines


def apt_packages(script):
    """The system packages that a run script installs with apt or apt-get."""
    return sorted({w for words, _ in install_lines(script, 'apt(?:-get)?') for w in words
                   if re.fullmatch(r'[a-z0-9][a-z0-9+.:-]*', w)})


def constraints(listed, wanted):
    """The versions to download: those the image's authors installed (`listed`, from pip list), unless a run script asks
    for a version of its own. `pip install -U pytest` would otherwise bring the newest pytest, with which the plugin of
    the image's libtmux 0.58 does not load; in caps-log that cost all tests of eight of twelve groups (2026-12-12)."""
    plain = lambda name: re.sub(r'[-_.]+', '-', name).lower()
    own = {plain(re.match(r'[\w.-]+', w).group(0)) for w in wanted if re.search(r'[=<>~!@]', w)}
    return sorted(x for x in listed.split() if re.fullmatch(r'[\w.-]+==[\w.!+-]+', x) and plain(x.split('==')[0]) not in own)


def wheelhouse(image, lines, folder):
    """Download what the install lines need into `folder`, then try every line offline, each in a fresh container.
    Returns (packages that cannot be had, error). One that is missing is no error (mysqlclient has no wheel and does not
    build in skeema's image): admission's reference run decides whether the tests pass without it."""
    folder.mkdir()
    mount = ['-v', '%s:/wheels' % folder.resolve().as_posix()]
    run = lambda *rest, network=True: admission.docker(
        ['run', '--rm', '--user', 'root', *([] if network else ['--network', 'none']), *mount, '--entrypoint', 'python3',
         image, *rest], 1800)
    code, listed, err = run('-c', INSTALLED, network=False)
    if code != 0:
        return [], 'cannot list the packages of the image: %s' % err.strip()[-400:]
    wanted = sorted({w for words in lines for w in words} | {RERUN})
    (folder / 'constraints.txt').write_text('\n'.join(constraints(listed, wanted)) + '\n', encoding='utf-8', newline='\n')
    fetch = lambda *words: run('-m', 'pip', 'download', '-q', '-d', '/wheels', *words)[0] == 0
    missing = []
    if not fetch('-c', '/wheels/constraints.txt', *wanted):
        missing = [w for w in wanted if not fetch('-c', '/wheels/constraints.txt', w) and not fetch(w)]
    if RERUN in missing:
        return missing, 'cannot download %s' % RERUN
    for words in lines + [[RERUN]]:
        words = [w for w in words if w not in missing]
        code, _, err = run('-m', 'pip', 'install', '-q', '--no-index', '--find-links', '/wheels', *words,
                           network=False) if words else (0, '', '')
        if code != 0:
            return missing, 'the packages do not install offline: %s' % err.strip()[-400:]
    return missing, None


def system_packages(image, names, folder):
    """Download system packages and what they need as .deb files into `folder`, and try offline that the run scripts'
    own apt-get lines succeed once they are installed. Returns the packages that cannot be had."""
    folder.mkdir()
    mount = ['-v', '%s:/debs' % folder.resolve().as_posix()]
    fetch = ('apt-get update -qq || exit 9; for p in "$@"; do apt-get install -y -qq --download-only "$p" >/dev/null 2>&1 '
             '|| echo "$p"; done; cp /var/cache/apt/archives/*.deb /debs/ 2>/dev/null; exit 0')
    code, printed, err = admission.docker(['run', '--rm', '--user', 'root', *mount, '--entrypoint', 'bash', image, '-c', fetch,
                                           'fetch', *names], 1800)
    missing = printed.split() if code == 0 else list(names)
    there = [n for n in names if n not in missing]
    code, _, err = admission.docker(['run', '--rm', '--network', 'none', '--user', 'root', '-e', 'DEBIAN_FRONTEND=noninteractive',
                                     *mount, '--entrypoint', 'bash', image, '-c', 'set -e; ls /debs/*.deb >/dev/null 2>&1 && '
                                     'apt-get install -y -qq /debs/*.deb; apt-get install -y -qq "$@"', 'try',
                                     *there], 1800)        # apt finds the order in which the files can be installed
    if code != 0:
        shutil.rmtree(folder)
        return list(names)
    return missing


def build_packages(image, names, tests):
    """Build the pip packages that could not be downloaded, with the run scripts' system packages installed (skeema:
    mysqlclient needs libmysqlclient-dev). Returns the names that still cannot be had."""
    mount = ['-v', '%s:/wheels' % (tests / 'wheels').resolve().as_posix(), '-v', '%s:/debs' % (tests / 'debs').resolve().as_posix()]
    build = 'apt-get install -y -qq /debs/*.deb >/dev/null 2>&1; exec python3 -m pip wheel -q -w /wheels -c /wheels/constraints.txt "$1"'
    return [name for name in names if admission.docker(
        ['run', '--rm', '--user', 'root', '-e', 'DEBIAN_FRONTEND=noninteractive', *mount, '--entrypoint', 'bash', image, '-c',
         build, 'build', name], 1800)[0] != 0] if (tests / 'debs').exists() else list(names)


def retry_plugin(source):
    """The benchmark's own pytest plugin (programbench.eval.pytest_timeout_retry), as a module's text."""
    text = (source / 'src' / 'programbench' / 'eval' / 'pytest_timeout_retry.py').read_text(encoding='utf-8')
    return re.search(r'PYTEST_TIMEOUT_RETRY_PLUGIN_SOURCE = r"""(.*?)"""', text, re.S).group(1)


def download(url, dest):
    request = urllib.request.Request(url, headers={'User-Agent': 'orgbench-port'})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=300) as reply, open(dest, 'wb') as out:
                shutil.copyfileobj(reply, out)
            return
        except OSError:
            if attempt == 3:
                raise
            time.sleep(10 * (attempt + 1))


def write_files(dest, write, toml, prompt):
    """Everything of a ported task but its tests."""
    for place in ('tests', 'environment', 'solution'):
        (dest / place).mkdir(parents=True, exist_ok=True)
    write('task.toml', toml)
    write('instruction.md', statement(prompt))
    main_service = 'services:\n  main:\n    pull_policy: missing\n'
    write('environment/docker-compose.yaml', main_service + KEEP_COPY)
    write('tests/docker-compose.yaml', main_service + '    volumes:\n      - type: bind\n        source: .\n'
          '        target: /tests\n        read_only: true\n')
    shutil.copyfile(SCRIPTS / 'programbench_grade.py', dest / 'tests' / 'grade.py')
    write('tests/test.sh', '#!/usr/bin/env bash\nset -euo pipefail\nmkdir -p /logs/verifier\npython3 /tests/grade.py\n')
    write('solution/solve.sh', '#!/usr/bin/env bash\n# Admission check only, see scripts/port_programbench.py.\nset -euo '
          'pipefail\ncd /workspace\nprintf \'#!/bin/sh\\ncp /opt/orgbench-reference-executable ./executable\\n\' '
          '> compile.sh\nchmod +x compile.sh\n')


def port_task(run, source, instance, name, dest, prompt, revisions, cpus, memory, refresh=False):
    folder = source / 'src' / 'programbench' / 'data' / 'tasks' / instance
    about_text = (folder / 'task.yaml').read_text(encoding='utf-8')
    about = {k: yaml_value(about_text, k) for k in ('repository', 'commit', 'language', 'difficulty')}
    hashes = re.findall(r'^- ([0-9a-f]{64})$', about_text, re.M)
    groups = test_list(json.loads((folder / 'tests.json').read_text(encoding='utf-8')))
    counted = sum(len(set(g['tests']) - set(g['ignored'])) for g in groups.values())
    if not counted:
        raise ValueError('no tests')
    tagged = 'programbench/%s:%s' % (instance.replace('__', '_1776_'), TAG)
    _, error = admission.ensure_image(run, tagged)
    if error:
        raise ValueError(error)
    code, out, _ = admission.docker(['image', 'inspect', '--format', '{{index .RepoDigests 0}}', tagged], 120)
    if code or '@sha256:' not in out:
        raise ValueError('no digest for %s' % tagged)
    # the benchmark lists the executable's hash for most tasks only; take it from the image as well
    code, printed, _ = admission.docker(['run', '--rm', '--network', 'none', '--user', 'root', '--entrypoint', 'sha256sum',
                                         tagged, '/workspace/executable'], 300)
    if code or not re.match(r'[0-9a-f]{64} ', printed):
        raise ValueError('no reference executable in %s' % tagged)
    hashes = sorted(set(hashes) | {printed[:64]})
    write = lambda path, text: (dest / path).write_text(text, encoding='utf-8', newline='\n')
    if refresh:
        listed = json.loads((dest / 'tests' / 'tests.json').read_text(encoding='utf-8'))['groups']
        counted = sum(len(set(g['tests']) - set(g['ignored'])) for g in listed.values())        # after calibration
    write_files(dest, write, task_toml(name, instance, about, out.strip(), revisions, counted, cpus, memory), prompt)
    if refresh:
        valid, why = admission.harbor_task_check(dest)
        if not valid:
            raise ValueError('Harbor does not accept the ported task: %s' % why)
        return {'image': out.strip(), 'tests': counted, 'refreshed': True}
    write('tests/tests.json', json.dumps({'hashes': hashes, 'groups': groups}, indent=0) + '\n')
    (dest / 'tests' / 'groups').mkdir()
    for group in groups:
        download(TESTS_URL % (revisions[1], instance, 'tests/%s.tar.gz' % group), dest / 'tests' / 'groups' / (group + '.tar.gz'))
    scripts = run_scripts(dest / 'tests' / 'groups')
    lines = list({tuple(w): w for script, files in scripts.values() for w in pip_packages(script, files)}.values())
    missing, error = wheelhouse(out.strip(), lines, dest / 'tests' / 'wheels')
    if error:
        raise ValueError(error)
    system = {group: names for group, (script, _) in scripts.items() for names in [apt_packages(script)] if names}
    if system:
        no_system = system_packages(out.strip(), sorted({n for names in system.values() for n in names}), dest / 'tests' / 'debs')
        missing = build_packages(out.strip(), missing, dest / 'tests') + no_system
        write('tests/tests.json', json.dumps({'hashes': hashes, 'groups': groups, 'apt': system}, indent=0) + '\n')
    (dest / 'tests' / 'plugins').mkdir()
    write('tests/plugins/programbench_pytest_timeout.py', retry_plugin(source))
    other = sorted({m.group(0)[:100] for s, _ in scripts.values() for m in re.finditer(
        r'\b(?:apt-get|apt|npm|cargo install|go install|gem|curl|wget|git clone)\b[^\n]*', s)})
    for notice in ('LICENSE', 'ATTRIBUTION.md'):
        try:
            download(TESTS_URL % (revisions[1], instance, notice), dest / 'tests' / notice)
        except OSError:
            pass
    valid, why = admission.harbor_task_check(dest)
    if not valid:
        raise ValueError('Harbor does not accept the ported task: %s' % why)
    tomllib.loads((dest / 'task.toml').read_text(encoding='utf-8'))
    return {'repository': '/workspace', 'image': out.strip(), 'tests': counted, 'groups': len(groups),
            'pip': sorted({w for words in lines for w in words}), 'apt': system, 'not_available': missing,
            'other_installs': other, 'about': about}


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('repository', type=Path)
    parser.add_argument('prompt', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--tests-revision', required=True)
    parser.add_argument('--tasks', nargs='+', required=True)
    parser.add_argument('--cpus', type=int, default=8)
    parser.add_argument('--memory-mb', type=int, default=16384)
    parser.add_argument('--floor-gib', type=float, default=160)
    parser.add_argument('--refresh', action='store_true')
    args = parser.parse_args(argv[1:])
    instances = sorted(p.name for p in (args.repository / 'src' / 'programbench' / 'data' / 'tasks').iterdir() if p.is_dir())
    revision = (args.repository / '.git' / 'HEAD').read_text(encoding='utf-8').strip()
    if revision.startswith('ref: '):
        revision = (args.repository / '.git' / revision[5:]).read_text(encoding='utf-8').strip()
    args.out.mkdir(parents=True, exist_ok=True)
    run, failed = admission.Run(args.out, args.floor_gib), 0
    with open(args.out / 'ported.jsonl', 'a', encoding='utf-8') as log:
        for instance in args.tasks:
            name = short_name(instance, instances)
            dest = args.out / name
            record = {'source': SOURCE, 'task': name, 'task_dir': dest.as_posix(), 'ported_from': instance}
            if (dest / 'task.toml').exists() != args.refresh:
                print(name, 'already ported' if not args.refresh else 'not ported, nothing to refresh')
                continue
            if not args.refresh:
                shutil.rmtree(dest, ignore_errors=True)
            try:
                record.update(port_task(run, args.repository, instance, name, dest, args.prompt.read_text(encoding='utf-8'),
                                        (revision, args.tests_revision), args.cpus, args.memory_mb, args.refresh))
                print(name, record['tests'], 'tests', flush=True)
            except (ValueError, KeyError, OSError) as error:
                record['error'] = '%s: %s' % (type(error).__name__, error)
                failed += 1
                if not args.refresh:
                    (dest / 'task.toml').unlink(missing_ok=True)
                print(name, record['error'], flush=True)
            if not args.refresh:
                log.write(json.dumps(record, ensure_ascii=False) + '\n')
                log.flush()
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
