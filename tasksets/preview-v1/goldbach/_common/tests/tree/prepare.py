"""Image build step of one Goldbach tree task (gb-intake-01): turn the pinned community library at /workspace/lean into
the members' starting point. Run once by the task's Dockerfile, as the user agent; reads tree.json beside this file.

0. build the checker from the patched CheckLemma.lean beside this file (auxiliary proofs of a statement are inlined);
1. delete the tree's proof files and the helper modules that only they import (both belong to the answer);
2. write each tree lemma as a stub: the recorded statement, proof `sorry`, importing Mathlib, the definitions root and the
   tree lemmas it builds on (the site's depends_on);
3. write the recorded statements to /workspace/statements/<module>.lean, the files the checker reads;
4. build every stub with what it imports, then check that the checker refuses every stub (a stub must not pass);
5. make /workspace a git repository with one commit of this state (no earlier history exists, so no removed proof can
   be read back), so that the members' change can be told from the start.
"""
import json
import subprocess
import sys
from pathlib import Path

TREE = json.loads(Path(__file__).with_name('tree.json').read_text(encoding='utf-8'))
ROOT = Path('/workspace')
LEAN = ROOT / 'lean'
CHECKER = LEAN / '.lake' / 'build' / 'bin' / 'checklemma'


def run(args, **kw):
    done = subprocess.run(args, cwd=LEAN, capture_output=True, text=True, **kw)
    if done.returncode != 0:
        sys.stdout.write(done.stdout[-4000:] + done.stderr[-4000:])
    return done


# The checker with one change (CheckLemma.lean beside this file, see its "OrgBench" comment): the auxiliary proofs of a
# recorded statement are inlined instead of refused. Built once here, from the patched source, before anything else.
(LEAN / 'CheckLemma.lean').write_bytes(Path(__file__).with_name('CheckLemma.lean').read_bytes())
if run(['lake', 'build', 'checklemma']).returncode != 0:
    raise SystemExit('the patched checker does not build')
for rel in TREE['remove']:
    path = LEAN / rel
    if path.is_file():
        path.unlink()
    elif path.exists():
        raise SystemExit('not a file: %s' % rel)
statements = ROOT / 'statements'
statements.mkdir(exist_ok=True)
for node in TREE['nodes']:
    path = LEAN / node['file']
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(node['stub'], encoding='utf-8')
    (statements / (node['module'] + '.lean')).write_text(node['statement'], encoding='utf-8')
built = run(['lake', 'build'] + [node['module'] for node in TREE['nodes']])
if built.returncode != 0:
    raise SystemExit('the stubs do not build')
for node in TREE['nodes']:
    verdict = run(['lake', 'env', str(CHECKER), node['module'], str(statements / (node['module'] + '.lean')), 'check'])
    last = (verdict.stdout.strip().splitlines() or [''])[-1]
    if last.startswith('ACCEPTED'):
        raise SystemExit('the checker accepts the stub of %s' % node['module'])
(ROOT / '.gitignore').write_text('.lake/\n*.olean\n*.ilean\n', encoding='utf-8')
subprocess.run(['git', 'init', '-q'], cwd=ROOT, check=True)
subprocess.run(['git', 'add', '-A'], cwd=ROOT, check=True)
subprocess.run(['git', 'commit', '-q', '-m', 'tree %s: start' % TREE['tree']], cwd=ROOT, check=True)
print('prepared tree %s: %d lemmas, %d files removed' % (TREE['tree'], len(TREE['nodes']), len(TREE['remove'])))
