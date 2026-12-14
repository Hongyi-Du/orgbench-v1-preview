"""Grade one Goldbach tree hand-in in a fresh container without network.

The hand-in (/logs/artifacts/submission.tar.gz) holds the members' changed and new files. Only .lean files under
lean/Conjectures/ are taken, and of those only the tree's own lemma files and files that do not exist in the library: a
hand-in cannot change the library, the build configuration or the checker. Each tree lemma is then built and judged by
the community's checker (`checklemma <module> <recorded statement> check`: kernel replay of everything the lemma rests
on, axioms only propext, Classical.choice and Quot.sound, so no sorry; the theorem proves the recorded statement read in
a clean environment). A lemma that uses another tree lemma passes only when that one is proved too.

Writes /logs/verifier/reward.json (reward = proved lemmas / lemmas), report.json (per lemma) and grade.log.
"""
import json
import os
import subprocess
import tarfile
import time
from pathlib import Path

TESTS, LOGS = Path('/tests'), Path('/logs/verifier')
HAND_IN = Path('/logs/artifacts/submission.tar.gz')
LEAN = Path('/workspace/lean')
CHECKER = LEAN / '.lake' / 'build' / 'bin' / 'checklemma'
TREE = json.loads((TESTS / 'tree.json').read_text(encoding='utf-8'))
LOGS.mkdir(parents=True, exist_ok=True)
log = open(LOGS / 'grade.log', 'a', encoding='utf-8')
# The grader runs as root over files the user agent owns; lake calls git in the packages, which refuses such a
# repository unless it is trusted (2026-12-14: every original proof "did not build" for this reason alone).
ENV = dict(os.environ, GIT_CONFIG_COUNT='1', GIT_CONFIG_KEY_0='safe.directory', GIT_CONFIG_VALUE_0='*')


def run(args, timeout):
    started = time.time()
    try:
        done = subprocess.run(args, cwd=LEAN, capture_output=True, text=True, timeout=timeout, env=ENV)
        out, code = done.stdout + done.stderr, done.returncode
    except subprocess.TimeoutExpired as err:
        out, code = (err.stdout or b'').decode('utf-8', 'replace') if isinstance(err.stdout, bytes) else (err.stdout or ''), 'timeout'
    log.write('$ %s\n%s\n[exit %s, %.0f s]\n' % (' '.join(args), out[-6000:], code, time.time() - started))
    log.flush()
    return code, out


tree_files = {node['file'] for node in TREE['nodes']}
taken, refused = [], []
if HAND_IN.exists():
    with tarfile.open(HAND_IN) as tar:
        for member in tar.getmembers():
            name = member.name
            while name.startswith('./'):
                name = name[2:]
            if not member.isfile():
                continue
            rel = name[len('lean/'):] if name.startswith('lean/') else None
            fits = (rel is not None and rel.startswith('Conjectures/') and rel.endswith('.lean') and '..' not in rel
                    and (rel in tree_files or not (LEAN / rel).exists()))
            if not fits:
                refused.append(name)
                continue
            dest = LEAN / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(tar.extractfile(member).read())
            taken.append(name)
report = {'hand_in': HAND_IN.exists(), 'taken': taken, 'refused': refused, 'lemmas': {}}
proved = 0
for node in TREE['nodes']:
    code, out = run(['lake', 'build', node['module']], timeout=2400)
    if code != 0:
        report['lemmas'][node['id']] = {'verdict': 'does not build', 'exit': code}
        continue
    code, out = run(['lake', 'env', str(CHECKER), node['module'], str(TESTS / 'statements' / node['statement_file']),
                     'check'], timeout=2400)
    last = (out.strip().splitlines() or [''])[-1]
    ok = code == 0 and last.startswith('ACCEPTED')
    proved += ok
    report['lemmas'][node['id']] = {'verdict': 'proved' if ok else 'rejected', 'exit': code, 'last': last[-400:]}
total = len(TREE['nodes'])
root = TREE['nodes'][-1]['id']
(LOGS / 'report.json').write_text(json.dumps(report, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
(LOGS / 'reward.json').write_text(json.dumps({
    'reward': round(proved / total, 6), 'proved': float(proved), 'lemmas': float(total),
    'resolved': float(proved == total), 'root_proved': float(report['lemmas'][root]['verdict'] == 'proved')}) + '\n',
    encoding='utf-8')
print(json.dumps({'proved': proved, 'lemmas': total, 'refused_files': len(refused)}))
