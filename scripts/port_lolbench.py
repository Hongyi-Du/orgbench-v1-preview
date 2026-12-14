"""Port LoLBench tasks (arXiv 2609.37143, Hugging Face lolbench26/LoLBench, MIT) into OrgBench's Harbor layout, so that
scripts/admission_dynamic.py and the preview runner can run them. LoLBench tasks are already Harbor tasks; porting
changes how a task runs, never what the agent is given or what the grader checks:

  images    both containers (agent and separate verifier) use the published image, pinned by the digest the registry
            gave for the tag (--images, written by the image-size script);
  network   [environment] and [agent] run with no-network. LoLBench declares an allowlist of model API hosts for
            command-line agents inside the container; OrgBench's members run outside it, so nothing is let through.
            The verifier is run offline too; --verifier-network public restores the declared setting for a task whose
            grader needs it;
  workdir   commands start in the repository the statement names (the image's own working folder differs by task);
  submit    a collect hook: when the attempt ends without /logs/artifacts/solution.patch, the task's own
            `lolbench-submit` writes it from the working tree. A patch the agent submitted itself is left alone, and an
            unchanged tree still gives an empty patch, which the grader scores 0;
  folder    instruction.md, tests/ and solution/ are copied as they are; environment/ without environment/repo, a
            build context that the published image makes unnecessary.

metadata.orgbench_port in the ported task.toml records the source revision, the repository's folder and the commits
that must not be in the agent's image (the merge commit and the pull request's head), which the image scan checks.

Writes OUT_DIR/<task>/ and OUT_DIR/ported.jsonl (source, task, task_dir, changes; the format admission_dynamic.py
reads). Usage:
  python -I -S -B -X utf8 scripts/port_lolbench.py SOURCE_DIR IMAGES.json OUT_DIR --revision SHA [--tasks NAME ...]
         [--verifier-network no-network|public]
"""
import argparse
import json
import re
import shutil
import sys
import tomllib
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import admission_dynamic as admission  # noqa: E402  (toml_set and Harbor's task check)

SOURCE = 'LoLBench'
PATCH = '/logs/artifacts/solution.patch'
COMMIT = re.compile(r'\b[0-9a-f]{40}\b')


def toml_drop(text, table, key):
    """Remove the one-line `key = ...` of [table] from a TOML text; the text is returned unchanged without it."""
    lines = text.splitlines()
    header = next((i for i, x in enumerate(lines) if x.strip() == '[%s]' % table), None)
    if header is None:
        return text
    end = next((j for j in range(header + 1, len(lines)) if lines[j].lstrip().startswith('[')), len(lines))
    kept = [x for i, x in enumerate(lines) if not (header < i < end and re.match(r'\s*%s\s*=' % re.escape(key), x))]
    return '\n'.join(kept) + '\n'


def repo_folder(solve_sh):
    """The repository's folder in the image: the one solution/solve.sh changes into."""
    found = re.findall(r'^cd (/workspace/[\w.+-]+)\s*$', solve_sh, re.M)
    if len(found) != 1:
        raise ValueError('solve.sh names %d repository folders' % len(found))
    return found[0]


def forbidden_commits(config, spec, dockerfile):
    """Commits of the reference change: every full hash the task's evaluator files name, except the base commit."""
    base = {(config.get('metadata') or {}).get('base_commit'), spec.get('base_commit')}
    named = [v for k, v in (config.get('metadata') or {}).items() if k.endswith('commit') and isinstance(v, str)]
    named += [v for k, v in spec.items() if ('commit' in k or k.endswith('_sha')) and isinstance(v, str)
              and 'base' not in k]
    named += re.findall(r'^ARG MERGE_COMMIT=([0-9a-f]{40})', dockerfile, re.M)
    return sorted({c for text in named for c in COMMIT.findall(text)} - base)


def port_toml(text, image, repo, commits, revision, verifier_network='no-network'):
    """The ported task.toml. Checked against the original: only the intended settings may differ."""
    before = tomllib.loads(text)
    for table in ('environment', 'verifier.environment'):
        text = admission.toml_set(text, table, 'docker_image', image)
    text = admission.toml_set(text, 'environment', 'network_mode', 'no-network')
    text = admission.toml_set(text, 'environment', 'workdir', repo)
    text = admission.toml_set(text, 'agent', 'network_mode', 'no-network')
    text = toml_drop(text, 'agent', 'allowed_hosts')
    for table in ('verifier', 'verifier.environment'):
        text = admission.toml_set(text, table, 'network_mode', verifier_network)
    text = text.rstrip('\n') + '\n\n'.join([
        '\n\n[[verifier.collect]]\ncommand = "cd %s && { [ -s %s ] || lolbench-submit; }"\ntimeout_sec = 900.0\n'
        'user = "%s"' % (repo, PATCH, before['agent']['user']),
        '[metadata.orgbench_port]\nsource = "huggingface.co/datasets/lolbench26/LoLBench"\nrevision = "%s"\n'
        'repository = "%s"\nforbidden_commits = %s\n' % (revision, repo, json.dumps(commits))])
    after = tomllib.loads(text)
    expected = json.loads(json.dumps(before))
    expected['environment'].update(docker_image=image, network_mode='no-network', workdir=repo)
    expected['agent'].update(network_mode='no-network')
    expected['agent'].pop('allowed_hosts', None)
    expected['verifier'].update(network_mode=verifier_network, collect=after['verifier']['collect'])
    expected['verifier']['environment'].update(docker_image=image, network_mode=verifier_network)
    expected['metadata']['orgbench_port'] = after['metadata']['orgbench_port']
    if after != expected:
        raise ValueError('the ported task.toml differs from the original in more than the port')
    return text


def port_task(src, dest, image, revision, verifier_network='no-network'):
    text = (src / 'task.toml').read_text(encoding='utf-8')
    config = tomllib.loads(text)
    repo = repo_folder((src / 'solution' / 'solve.sh').read_text(encoding='utf-8'))
    spec = json.loads((src / 'tests' / 'private' / 'spec.json').read_text(encoding='utf-8'))
    dockerfile = src / 'environment' / 'Dockerfile'
    commits = forbidden_commits(config, spec, dockerfile.read_text(encoding='utf-8') if dockerfile.exists() else '')
    ported = port_toml(text, image, repo, commits, revision, verifier_network)
    if dest.exists():
        raise ValueError('already exists: %s' % dest.as_posix())
    dest.mkdir(parents=True)
    (dest / 'task.toml').write_text(ported, encoding='utf-8', newline='\n')
    shutil.copyfile(src / 'instruction.md', dest / 'instruction.md')
    shutil.copytree(src / 'environment', dest / 'environment',
                    ignore=lambda folder, names: {'repo'} & set(names) if Path(folder) == src / 'environment' else set())
    for name in ('tests', 'solution'):
        shutil.copytree(src / name, dest / name)
    valid, why = admission.harbor_task_check(dest)
    if not valid:
        raise ValueError('Harbor does not accept the ported task: %s' % why)
    return {'repository': repo, 'forbidden_commits': commits,
            'dropped_build_context': (src / 'environment' / 'repo').exists()}


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('source_dir')
    parser.add_argument('images_json')
    parser.add_argument('out_dir')
    parser.add_argument('--revision', required=True)
    parser.add_argument('--tasks', nargs='*', default=[])
    parser.add_argument('--verifier-network', default='no-network', choices=('no-network', 'public'))
    args = parser.parse_args(argv[1:])
    source, out = Path(args.source_dir), Path(args.out_dir)
    images = json.loads(Path(args.images_json).read_text(encoding='utf-8'))
    tasks = args.tasks or sorted(p.parent.name for p in source.glob('*/task.toml'))
    out.mkdir(parents=True, exist_ok=True)
    failed = 0
    with open(out / 'ported.jsonl', 'a', encoding='utf-8') as log:
        for task in tasks:
            record = {'source': SOURCE, 'task': task, 'task_dir': (out / task).as_posix(),
                      'ported_from': (source / task).as_posix(), 'verifier_network': args.verifier_network}
            entry = images[task]
            image = '%s@%s' % (entry['image'].rsplit(':', 1)[0], entry['digest'])
            try:
                record.update(port_task(source / task, out / task, image, args.revision, args.verifier_network))
            except (ValueError, KeyError, OSError) as error:
                record['error'] = '%s: %s' % (type(error).__name__, error)
                failed += 1
                print(task, record['error'])
            log.write(json.dumps(record, ensure_ascii=False) + '\n')
    print('ported %d of %d into %s' % (len(tasks) - failed, len(tasks), out.as_posix()))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
