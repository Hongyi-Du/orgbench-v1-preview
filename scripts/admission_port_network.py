"""Port several-service tasks for OrgBench's offline runs (docs/admission.md, condition 5).

Harbor 0.24's offline mode (network_mode = "no-network") moves every service that declares no network of its own into
the network namespace of one egress-control container: a service that exposes ports cannot start ("conflicting
options: port exposing and the container type network mode") and services can no longer reach each other by name.
Harbor leaves a network that the task declares itself as it is. For each given task whose
environment/docker-compose.yaml has services, this script writes a ported copy in which
  - every service that declares neither `network_mode` nor `networks`, and `main` (added when the file lacks it), joins
    one internal network, `orgbench-offline` (Docker `internal: true`: no route out; service names still resolve);
  - every network the task declares itself is made internal too;
  - a service whose `network_mode` shares another service's namespace (`service:<name>`, `container:<name>`) or is
    `none` is kept; any other `network_mode` (host, bridge, ...) and external networks are refused.
Only environment/docker-compose.yaml changes: nothing the agent is given or the grader checks (the admission runner
rewrites the copy's task.toml as for every task). Then run scripts/admission_dynamic.py on OUT_DIR/ported.jsonl with
--probe, which also checks from the agent's container that the internet cannot be reached.

Writes OUT_DIR/<task>/ (a full copy of the original folder) and OUT_DIR/ported.jsonl: one record per task in the
static format (source, task, task_dir) plus ported_from and changes, or error.
Usage: python -I -B -X utf8 scripts/admission_port_network.py STATIC.jsonl OUT_DIR --tasks SOURCE:TASK [...]
"""
import argparse
import copy
import json
import shutil
import sys
from pathlib import Path

import yaml

NETWORK = 'orgbench-offline'
KEPT_MODES = ('service:', 'container:')


def port_compose(document):
    """Return (ported document, list of changes) or raise ValueError when the file cannot be ported."""
    if not isinstance(document, dict) or not isinstance(document.get('services'), dict):
        raise ValueError('no services table')
    doc = copy.deepcopy(document)
    services = doc['services']
    changes = []
    networks = doc.get('networks') or {}
    if not isinstance(networks, dict):
        raise ValueError('top-level networks is not a table')
    for name, config in list(networks.items()):
        config = dict(config or {})
        if config.get('external'):
            raise ValueError('network %s is external' % name)
        if config.get('internal') is not True:
            config['internal'] = True
            changes.append('network %s made internal' % name)
        networks[name] = config
    if 'main' not in services:
        services['main'] = {}
        changes.append('main added')
    for name, config in services.items():
        if config is None:
            config = services[name] = {}
        if not isinstance(config, dict):
            raise ValueError('service %s is not a table' % name)
        mode = config.get('network_mode')
        if mode is not None:
            mode = str(mode)
            if not (mode == 'none' or mode.startswith(KEPT_MODES)):
                raise ValueError('service %s has network_mode %s' % (name, mode))
            changes.append('service %s keeps network_mode %s' % (name, mode))
            continue
        if 'networks' in config:
            changes.append('service %s keeps its own networks' % name)
            continue
        config['networks'] = [NETWORK]
        changes.append('service %s joins %s' % (name, NETWORK))
    if NETWORK in networks:
        raise ValueError('the task already declares a network named %s' % NETWORK)
    networks[NETWORK] = {'internal': True}
    doc['networks'] = networks
    return doc, changes


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('static_jsonl')
    parser.add_argument('out_dir')
    parser.add_argument('--tasks', nargs='+', required=True)
    args = parser.parse_args(argv[1:])
    static = [json.loads(x) for x in Path(args.static_jsonl).read_text(encoding='utf-8').splitlines() if x]
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    records = []
    for spec in args.tasks:
        source, _, task = spec.partition(':')
        matches = [r for r in static if r['source'] == source and r['task'] == task]
        if not matches:
            records.append({'source': source, 'task': task, 'error': 'not in %s' % args.static_jsonl})
            continue
        rec = matches[0]
        original = Path(rec['task_dir'])
        compose = original / 'environment' / 'docker-compose.yaml'
        result = {'source': source, 'task': task, 'ported_from': original.as_posix()}
        try:
            if not compose.exists():
                raise ValueError('no environment/docker-compose.yaml')
            ported, changes = port_compose(yaml.safe_load(compose.read_text(encoding='utf-8')))
            dest = out / task
            if dest.exists():
                raise ValueError('ported copy already exists: %s' % dest.as_posix())
            shutil.copytree(original, dest, symlinks=True)
            (dest / 'environment' / 'docker-compose.yaml').write_text(
                '# Ported for OrgBench offline runs by scripts/admission_port_network.py (docs/admission.md, '
                'condition 5).\n' + yaml.safe_dump(ported, sort_keys=False, allow_unicode=True), encoding='utf-8')
            result.update(task_dir=dest.as_posix(), changes=changes)
        except (ValueError, yaml.YAMLError, OSError) as error:
            result['error'] = '%s: %s' % (type(error).__name__, error)
        records.append(result)
        print(json.dumps(result, ensure_ascii=False))
    with open(out / 'ported.jsonl', 'a', encoding='utf-8') as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    return 1 if any(r.get('error') for r in records) else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
