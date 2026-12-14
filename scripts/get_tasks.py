"""Make the task folders of a task set: the files that OrgBench adds come from tasksets/<set>/, everything that belongs to
an official source is downloaded from there at a fixed revision and checked against its SHA-256. The result is the
Harbor task folder that passed admission and that the published experiments used, byte for byte.

    python scripts/get_tasks.py --list                                   what there is
    python scripts/get_tasks.py programbench/mdbook goldbach/*           some tasks
    python scripts/get_tasks.py                                          all 111 (about 2 GB)
    python scripts/get_tasks.py --check roadmapbench/*                   compare folders that are there already

Writes OUT/<source>/<task>/ (OUT: tasks-preview/). Downloads are kept in OUT/.downloads by their SHA-256, so files that
several tasks share are fetched once and an interrupted run goes on where it stopped. A finished folder is left alone.
Only the Python standard library is needed. The container images are not part of this: Docker pulls them by digest when a
task first runs (Goldbach's image is built from the task's Dockerfile).

The folders hold the hidden tests (tests/) and the reference solution (solution/). Harbor gives neither to the members;
keep them away from anything that solves the tasks.
"""
import argparse
import concurrent.futures
import fnmatch
import gzip
import hashlib
import io
import json
import shutil
import sys
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DONE = '.complete'          # written into a task folder when every file is there and checked


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def load(folder):
    """The task set: {id: record of tasks.json}."""
    return {r['id']: r for r in json.loads((folder / 'tasks.json').read_text(encoding='utf-8'))['tasks']}


def choose(tasks, patterns):
    """The ids that a pattern matches, in the order of the set. A pattern without a match is an error."""
    if not patterns:
        return list(tasks)
    for p in patterns:
        if not any(fnmatch.fnmatchcase(i, p) for i in tasks):
            raise SystemExit('no task matches %r; see --list' % p)
    return [i for i in tasks if any(fnmatch.fnmatchcase(i, p) for p in patterns)]


def fetch(entry, cache, tries=5):
    """The content of one listed file, from the cache or from its address; its SHA-256 must be the listed one."""
    path = cache / entry['sha256']
    if path.exists() and path.stat().st_size == entry['size']:
        data = path.read_bytes()
        if sha256(data) == entry['sha256']:
            return data
    for attempt in range(1, tries + 1):
        try:
            request = urllib.request.Request(entry['url'], headers={'User-Agent': 'orgbench-get-tasks'})
            with urllib.request.urlopen(request, timeout=300) as reply:
                data = reply.read()
            break
        except (OSError, urllib.error.HTTPError) as error:
            if attempt == tries or getattr(error, 'code', None) in (401, 403, 404):
                raise RuntimeError('%s: %s' % (entry['url'], error)) from error
            time.sleep(5 * attempt)
    if sha256(data) != entry['sha256']:
        raise RuntimeError('%s is not the file that was admitted (SHA-256 differs)' % entry['url'])
    cache.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix('.part%d' % id(entry))
    part.write_bytes(data)
    part.replace(path)
    return data


def pack(members):
    """A .tar.gz of {name: content} that is the same on every machine."""
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode='w', format=tarfile.PAX_FORMAT) as tar:
        for name in sorted(members):
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(members[name]), 0o644
            tar.addfile(info, io.BytesIO(members[name]))
    out = io.BytesIO()
    with gzip.GzipFile(fileobj=out, mode='wb', mtime=0, filename='') as packed:
        packed.write(raw.getvalue())
    return out.getvalue()


def content(folder, record, cache, jobs):
    """{relative path: bytes} of a task: the set's common files, its own files, and the downloaded ones. A path written
    ARCHIVE!MEMBER is a member of an archive that is packed here."""
    files = {}
    for part in (folder / record['source'] / '_common', folder / record['source'] / record['task']):
        files.update({p.relative_to(part).as_posix(): p.read_bytes() for p in part.rglob('*')
                      if p.is_file() and p.name != 'files.json'} if part.is_dir() else {})
    entries = json.loads((folder / record['source'] / record['task'] / 'files.json').read_text(encoding='utf-8'))
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        data = list(pool.map(lambda e: fetch(e, cache), entries))
    archives = {}
    for entry, blob in zip(entries, data):
        name, inside, member = entry['path'].partition('!')
        if inside:
            archives.setdefault(name, {})[member] = blob
        else:
            files[name] = blob
    files.update({name: pack(members) for name, members in archives.items()})
    return files


def differences(dest, files):
    """What is wrong with a folder that should hold exactly these files."""
    there = {p.relative_to(dest).as_posix() for p in dest.rglob('*') if p.is_file()} - {DONE}
    wrong = ['missing ' + name for name in sorted(set(files) - there)] + ['not listed ' + name for name in sorted(there - set(files))]
    return wrong + ['changed ' + name for name in sorted(set(files) & there) if (dest / name).read_bytes() != files[name]]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('tasks', nargs='*', help='SOURCE/TASK, * allowed (default: every task of the set)')
    parser.add_argument('--set', default='preview-v1', help='folder under tasksets/ (default: preview-v1)')
    parser.add_argument('--out', type=Path, default=ROOT / 'tasks-preview')
    parser.add_argument('--jobs', type=int, default=8, help='downloads at a time')
    parser.add_argument('--list', action='store_true', help='list the tasks and stop')
    parser.add_argument('--check', action='store_true', help='compare folders that exist with the set; write no task')
    args = parser.parse_args(argv)
    folder = ROOT / 'tasksets' / args.set
    tasks = load(folder)
    chosen = choose(tasks, args.tasks)
    if args.list:
        for i in chosen:
            r = tasks[i]
            print('%-34s %-12s %2d parts  %s' % (i, r['language'], r['parts'], r['about']))
        print('%d tasks' % len(chosen))
        return 0
    failed = 0
    for n, i in enumerate(chosen, 1):
        record, dest = tasks[i], args.out / i
        if not args.check and (dest / DONE).exists():
            print('%3d/%d %s is there' % (n, len(chosen), i), flush=True)
            continue
        if args.check and not dest.is_dir():
            print('%3d/%d %s is not there' % (n, len(chosen), i), flush=True)
            failed += 1
            continue
        try:
            files = content(folder, record, args.out / '.downloads', args.jobs)
        except RuntimeError as error:
            print('%3d/%d %s failed: %s' % (n, len(chosen), i, error), flush=True)
            failed += 1
            continue
        if args.check:
            wrong = differences(dest, files)
            failed += bool(wrong)
            print('%3d/%d %s %s' % (n, len(chosen), i, 'differs: ' + '; '.join(wrong[:5]) if wrong else 'is as admitted'), flush=True)
            continue
        if dest.exists():
            shutil.rmtree(dest)         # an unfinished folder of an earlier run
        for name, data in files.items():
            path = dest / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        (dest / DONE).write_text('%s %s\n' % (args.set, i), encoding='utf-8', newline='\n')
        print('%3d/%d %s: %d files, %.1f MB' % (n, len(chosen), i, len(files), sum(map(len, files.values())) / 1e6), flush=True)
    print('%d of %d tasks in %s' % (len(chosen) - failed, len(chosen), args.out))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
