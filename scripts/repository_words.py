"""The words and files of a ported task's starting repository, for scripts/unstated_names.py --repository.

For each task: the pinned image is made local (pulled when missing; disk floor and registry limit as in
scripts/admission_dynamic.py), a container without network prints the tracked files and every identifier in the text
files at HEAD, and both lists are saved. An image that this run pulled is removed again (--keep-image NAME keeps one).
No model, no test.

Usage: python -I -S -B -X utf8 scripts/repository_words.py TASKS_DIR OUT_DIR --tasks NAME [NAME ...]
       [--floor-gib 160] [--keep-image NAME ...]
Writes OUT_DIR/<task>.words.gz and <task>.files.gz (one entry per line) and OUT_DIR/repository-words.log; a task that
has its files is skipped.
"""
import argparse
import gzip
import sys
import time
import tomllib
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import admission_dynamic as admission  # noqa: E402

# git grep prints one match per line; awk keeps the first of each, so nothing large is sorted or stored. The setting goes
# into the throwaway container's global file: an older Git ignores safe.directory given with -c (prometheus_1)
WORDS = ("git config --global --add safe.directory '*'; cd %s && git ls-tree -r --name-only HEAD | sed 's/^/file /' && "
         "git grep -hoIE '[A-Za-z_][A-Za-z0-9_]{2,}' HEAD -- . | awk '!seen[$0]++'")


class Run(admission.Run):
    def say(self, text):
        line = '%s %s' % (admission.iso(), text)
        print(line, flush=True)
        with open(self.out / 'repository-words.log', 'a', encoding='utf-8') as f:
            f.write(line + '\n')


def words_of(run, task_dir, keep):
    task = tomllib.loads((task_dir / 'task.toml').read_text(encoding='utf-8'))
    image, folder = task['environment']['docker_image'], task['metadata']['orgbench_port']['repository']
    pulled, error = admission.ensure_image(run, image)
    if error:
        return error
    started = time.time()
    code, out, err = admission.docker(['run', '--rm', '--network', 'none', '--user', 'root', '--entrypoint', 'sh', image,
                                       '-c', WORDS % folder], 3600)
    if pulled and not keep:
        admission.docker(['image', 'rm', image], 600)
    lines = out.splitlines()
    found = {'files': [x[5:] for x in lines if x.startswith('file ')], 'words': [x for x in lines if ' ' not in x]}
    if code != 0 or min(map(len, found.values())) < 100:
        return 'exit %s, %s: %s' % (code, {k: len(v) for k, v in found.items()}, err.strip()[-300:])
    for kind, entries in found.items():
        with gzip.open(run.out / ('%s.%s.gz' % (task_dir.name, kind)), 'wt', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(entries) + '\n')
    run.say('%s: %d files, %d words in %.0f s' % (task_dir.name, len(found['files']), len(found['words']),
                                                 time.time() - started))
    return None


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('tasks_dir', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--tasks', nargs='+', required=True)
    parser.add_argument('--floor-gib', type=float, default=160)
    parser.add_argument('--keep-image', action='append', default=[])
    args = parser.parse_args(argv[1:])
    args.out.mkdir(parents=True, exist_ok=True)
    run, failed = Run(args.out, args.floor_gib), []
    for name in args.tasks:
        if all((args.out / ('%s.%s.gz' % (name, kind))).exists() for kind in ('files', 'words')):
            continue
        error = words_of(run, args.tasks_dir / name, name in args.keep_image)
        if error:
            run.say('%s FAILED: %s' % (name, error))
            failed.append(name)
    run.say('done; failed: %s' % (failed or 'none'))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
