"""Static admission check of Harbor tasks for OrgBench (docs/admission.md): everything that can be decided from the
task folder alone, without starting a container. The dynamic checks (reference passes and empty attempt fails three
times each with the network off, answer files absent from the agent's image, two concurrent runs, headroom) need
containers and are run separately.

Per task it checks:
  format       task.toml parses; instruction.md, tests/test.sh, solution/solve.sh and an environment
               (environment.docker_image or environment/Dockerfile) exist;
  pinned       the environment image is pinned (a digest, or an explicit tag other than latest; every Dockerfile FROM);
  grading      the verifier calls no language model and reads no agent trajectory: tests/ text files and the
               task.toml env tables are scanned for model SDKs/endpoints/keys and trajectory paths;
  services     the task needs no shared external service (env values like ${SERVER_HOSTNAME}, *_HOSTNAME keys);
  answer       the image build does not copy tests/ or solution/ (Dockerfile COPY/ADD); a prebuilt image needs the
               dynamic image scan;
  resources    cpus, memory_mb, storage_mb, gpus and the agent/verifier time limits are declared and fit the machine;
  network      the declared network mode (Harbor 0.24 defaults to public): recorded, not failed here, because OrgBench
               runs tasks with the network off and the dynamic check decides whether a task still works offline;
  granularity  how many graded items the score has: RoadmapBench phases (n_targets), 'binary' for an all-pass reward,
               'unknown' otherwise.
A task passes the static check when format, pinned, grading, services, answer and resources all pass.

Usage: python -I -S -B -X utf8 scripts/admission_static.py SOURCES.json OUT_DIR [--cpus 32] [--memory-mb 95000]
       [--gpus 1]
SOURCES.json: [{"name": ..., "dir": ..., "license": ..., "overview": optional tasks_overview.jsonl}, ...]
Writes OUT_DIR/admission-static.jsonl (one record per task) and OUT_DIR/admission-static-summary.md."""
import argparse
import json
import re
import sys
import tomllib
from collections import Counter
from pathlib import Path

LLM = re.compile(r'\b(import|from)\s+(openai|anthropic|litellm|google\.generativeai)\b|chat\.completions|'
                 r'messages\.create|evaluate_with_llm|\b(OPENAI|ANTHROPIC|LITELLM|LLM)_(API_KEY|BASE_URL|MODEL)\b',
                 re.I)
# an agent's trajectory file, not the word "trajectory" (physics and training tasks use it for their own data)
TRAJECTORY = re.compile(r'TRAJECTORY_PATH|trajectory\.json|/logs/agent/')
# a host outside the task's own containers: a value filled from the host machine's environment, or the host itself
# (compose service names and 127.0.0.1 inside the task's containers are per run and fine)
SERVICE_VALUE = re.compile(r'\$\{?[A-Z_]*HOST|host\.docker\.internal')
SKIP_NAMES = {'uv.lock', 'package-lock.json', 'pnpm-lock.yaml', 'yarn.lock', 'Cargo.lock', 'poetry.lock', 'go.sum'}
TEXT_SUFFIXES = {'.py', '.sh', '.toml', '.json', '.yaml', '.yml', '.js', '.ts', '.cfg', '.ini', '.txt', '.md', ''}


def env_tables(config):
    out = {}
    for section in ('environment', 'verifier', 'agent'):
        table = config.get(section) or {}
        out.update({'%s.%s' % (section, k): v for k, v in (table.get('env') or {}).items()})
        sub = table.get('environment') or {}
        out.update({'%s.environment.%s' % (section, k): v for k, v in (sub.get('env') or {}).items()})
    return out


def pinned_ref(ref):
    ref = ref.strip()
    if '@sha256:' in ref:
        return True
    last = ref.rsplit('/', 1)[-1]
    return ':' in last and not last.endswith(':latest')


def check(task_dir, overview, limits):
    rec = {'task': task_dir.name, 'task_dir': task_dir.as_posix(), 'problems': []}
    toml_path = task_dir / 'task.toml'
    try:
        config = tomllib.loads(toml_path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        rec['format'] = False
        rec['problems'].append('task.toml: %s' % error)
        return rec
    env = config.get('environment') or {}
    dockerfile = task_dir / 'environment' / 'Dockerfile'
    missing = [name for name, ok in (('instruction.md', (task_dir / 'instruction.md').exists()),
                                     ('tests/test.sh', (task_dir / 'tests' / 'test.sh').exists()),
                                     ('solution/solve.sh', (task_dir / 'solution' / 'solve.sh').exists()),
                                     ('environment', bool(env.get('docker_image')) or dockerfile.exists())) if not ok]
    rec['format'] = not missing
    rec['problems'] += ['missing %s' % m for m in missing]

    refs = [env['docker_image']] if env.get('docker_image') else []
    dockerfile_text = dockerfile.read_text(encoding='utf-8', errors='replace') if dockerfile.exists() else ''
    # upper-case FROM only: Python embedded in a Dockerfile heredoc has lower-case `from x import y` lines
    refs += [m.group(1) for m in re.finditer(r'^\s*FROM\s+(?:--platform=\S+\s+)?(\S+)', dockerfile_text, re.M)]
    stage_names = set(re.findall(r'^\s*FROM\s+\S+\s+(?:AS|as)\s+(\S+)', dockerfile_text, re.M))
    refs = [r for r in refs if r not in stage_names and r.lower() != 'scratch']
    rec['pinned'] = bool(refs) and all(pinned_ref(r) for r in refs)
    if not rec['pinned']:
        rec['problems'].append('image not pinned: %s' % refs)

    envs = env_tables(config)
    llm_hits = [k for k, v in envs.items() if LLM.search(k) or LLM.search(str(v))]
    traj_hits = [k for k, v in envs.items() if TRAJECTORY.search(k) or TRAJECTORY.search(str(v))]
    tests = task_dir / 'tests'
    for path in (sorted(p for p in tests.rglob('*') if p.is_file()) if tests.exists() else []):
        if path.name in SKIP_NAMES or path.suffix.lower() not in TEXT_SUFFIXES or path.stat().st_size > 2_000_000:
            continue
        text = path.read_text(encoding='utf-8', errors='replace')
        if LLM.search(text):
            llm_hits.append(path.relative_to(task_dir).as_posix())
        if TRAJECTORY.search(text):
            traj_hits.append(path.relative_to(task_dir).as_posix())
    rec['grading'] = not llm_hits and not traj_hits
    if llm_hits:
        rec['problems'].append('language model in grading: %s' % sorted(set(llm_hits))[:4])
    if traj_hits:
        rec['problems'].append('grading reads the agent trajectory: %s' % sorted(set(traj_hits))[:4])

    service_hits = [k for k, v in envs.items() if SERVICE_VALUE.search(str(v))]
    rec['services'] = not service_hits
    if service_hits:
        rec['problems'].append('shared external service: %s' % service_hits[:4])

    copies = re.findall(r'^\s*(?:COPY|ADD)\s+(?:--\S+\s+)*([^\n]+)$', dockerfile_text, re.M | re.I)
    leaked = [c.strip() for c in copies if re.search(r'(^|\s|/)(tests|solution)(/|\s|$)', c)]
    rec['answer'] = not leaked
    rec['answer_check'] = 'dockerfile' if dockerfile_text else 'image scan needed'
    if leaked:
        rec['problems'].append('image build copies answer files: %s' % leaked[:3])

    cpus, memory, storage = env.get('cpus'), env.get('memory_mb'), env.get('storage_mb')
    gpus = env.get('gpus') or 0
    agent_t = (config.get('agent') or {}).get('timeout_sec')
    verifier_t = (config.get('verifier') or {}).get('timeout_sec')
    rec.update({'cpus': cpus, 'memory_mb': memory, 'storage_mb': storage, 'gpus': gpus, 'agent_timeout_sec': agent_t,
                'verifier_timeout_sec': verifier_t,
                'separate_verifier': bool(((config.get('verifier') or {}).get('environment')))})
    declared = all(x is not None for x in (cpus, memory, storage, agent_t, verifier_t))
    fits = declared and cpus <= limits['cpus'] and memory <= limits['memory_mb'] and gpus <= limits['gpus']
    rec['resources'] = bool(fits)
    if not declared:
        rec['problems'].append('resources or time limits not declared')
    elif not fits:
        rec['problems'].append('does not fit the machine (cpus %s, memory_mb %s, gpus %s)' % (cpus, memory, gpus))

    rec['network'] = env.get('network_mode') or ({True: 'public', False: 'no-network'}.get(env.get('allow_internet'))
                                                  if env.get('allow_internet') is not None else 'public (default)')
    reward_toml = tests / 'reward.toml'
    if task_dir.name in overview:
        rec['granularity'] = '%s phases' % overview[task_dir.name]
    elif reward_toml.exists() and 'all-pass' in reward_toml.read_text(encoding='utf-8', errors='replace'):
        rec['granularity'] = 'binary'
    else:
        rec['granularity'] = 'unknown'
    rec['static_pass'] = all(rec.get(k) for k in ('format', 'pinned', 'grading', 'services', 'answer', 'resources'))
    return rec


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('sources')
    parser.add_argument('out_dir')
    parser.add_argument('--cpus', type=int, default=32)
    parser.add_argument('--memory-mb', type=int, default=95000)
    parser.add_argument('--gpus', type=int, default=1)
    args = parser.parse_args(argv[1:])
    limits = {'cpus': args.cpus, 'memory_mb': args.memory_mb, 'gpus': args.gpus}
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    sources = json.loads(Path(args.sources).read_text(encoding='utf-8'))
    lines = ['# Static admission check', '', 'Machine limits: %s. Checks: docs/admission.md.' % limits, '',
             '| source | license | tasks | static pass | format | pinned | grading | services | answer | resources '
             '| network (declared) | granularity |', '|' + '---|' * 12]
    with open(out / 'admission-static.jsonl', 'w', encoding='utf-8') as sink:
        for source in sources:
            overview = {}
            if source.get('overview'):
                for line in Path(source['overview']).read_text(encoding='utf-8').splitlines():
                    if line.strip():
                        row = json.loads(line)
                        overview[row['task_id']] = row.get('n_targets')
            recs = []
            for task_dir in sorted(p for p in Path(source['dir']).iterdir() if (p / 'task.toml').exists()):
                rec = check(task_dir, overview, limits)
                rec.update({'source': source['name'], 'license': source['license']})
                sink.write(json.dumps(rec, ensure_ascii=False) + '\n')
                recs.append(rec)
            fails = {k: sum(1 for r in recs if not r.get(k)) for k in ('format', 'pinned', 'grading', 'services',
                                                                     'answer', 'resources')}
            nets = Counter(r.get('network') for r in recs)
            grains = Counter((r.get('granularity') or '').split(' ')[-1] for r in recs)
            lines.append('| %s | %s | %d | %d | %s | %s | %s | %s | %s | %s | %s | %s |' % (
                source['name'], source['license'], len(recs), sum(1 for r in recs if r.get('static_pass')),
                *('%d fail' % fails[k] if fails[k] else 'ok' for k in ('format', 'pinned', 'grading', 'services',
                                                                       'answer', 'resources')),
                ', '.join('%s %d' % kv for kv in nets.most_common()),
                ', '.join('%s %d' % kv for kv in grains.most_common(3))))
    (out / 'admission-static-summary.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
