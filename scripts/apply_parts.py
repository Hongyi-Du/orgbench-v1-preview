"""Make the organization version of ported tasks: the same task folder with the accepted part list (scripts/part_list.py,
or scripts/program_parts.py for a program or a system to rebuild) behind the statement. Nothing else changes: the
original statement is the beginning of the new instruction.md, and tests/, solution/ and environment/ are copied byte
for byte. A single member that serves as the baseline gets this version too, so both sides read the same list.

Usage: python -I -S -B -X utf8 scripts/apply_parts.py TASKS_DIR PARTS_DIR OUT_DIR --tasks NAME [NAME ...]
"""
import argparse
import hashlib
import json
import shutil
import sys
import tomllib
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import admission_dynamic as admission  # noqa: E402  (Harbor's task check)
import part_list  # noqa: E402
import program_parts  # noqa: E402


def apply(task_dir, parts_file, dest):
    listed = json.loads(parts_file.read_text(encoding='utf-8'))
    statement = (task_dir / 'instruction.md').read_bytes().decode('utf-8')
    kind = program_parts.kind_of(task_dir)
    material = parts_file.parent / 'work' / kind.file       # a program or a system to rebuild: the list stands on this
    if material.exists():
        problems = program_parts.check_parts(listed, material.read_text(encoding='utf-8'), kind.file)
        block = program_parts.render(listed['parts'], kind.header)
    else:
        problems, block = part_list.check_parts(listed, statement), part_list.render(listed['parts'])
    if problems:
        raise ValueError('the part list does not fit this statement: %s' % problems[:3])
    if dest.exists():
        raise ValueError('already exists: %s' % dest.as_posix())
    shutil.copytree(task_dir, dest)
    (dest / 'instruction.md').write_bytes((statement.rstrip('\n') + block).encode('utf-8'))
    toml = (dest / 'task.toml').read_text(encoding='utf-8').rstrip('\n') + (
        '\n\n[metadata.orgbench_parts]\nparts = %d\nwritten_by = "%s"\nlist_sha256 = "%s"\n' % (
            len(listed['parts']), listed['model'], hashlib.sha256(block.encode('utf-8')).hexdigest()))
    tomllib.loads(toml)
    (dest / 'task.toml').write_text(toml, encoding='utf-8', newline='\n')
    valid, why = admission.harbor_task_check(dest)
    if not valid:
        raise ValueError('Harbor does not accept the task: %s' % why)
    return len(listed['parts'])


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('tasks_dir')
    parser.add_argument('parts_dir')
    parser.add_argument('out_dir')
    parser.add_argument('--tasks', nargs='+', required=True)
    args = parser.parse_args(argv[1:])
    failed = 0
    for task in args.tasks:
        try:
            count = apply(Path(args.tasks_dir) / task, Path(args.parts_dir) / task / 'parts.json',
                          Path(args.out_dir) / task)
            print('%s: %d parts' % (task, count))
        except (OSError, ValueError, KeyError) as error:
            failed += 1
            print('%s: %s' % (task, error))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
