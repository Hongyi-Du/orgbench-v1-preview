"""Grader of toy-stats: one phase per function; reward = phases passed / 4."""
import importlib.util
import json
import math
import sys
import traceback

sys.path.insert(0, '/app')


def load():
    spec = importlib.util.spec_from_file_location('stats_under_test', '/app/stats.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def close(a, b):
    return isinstance(a, (int, float)) and math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)


def phase_mean(m):
    return close(m.mean([1, 2, 3, 4]), 2.5) and close(m.mean([5]), 5.0) and close(m.mean([-1.5, 1.5, 3]), 1.0)


def phase_median(m):
    return close(m.median([3, 1, 2]), 2) and close(m.median([4, 1, 3, 2]), 2.5) and close(m.median([7]), 7)


def phase_mode(m):
    return m.mode([1, 2, 2, 3]) == 2 and m.mode([4, 4, 1, 1, 9]) == 1 and m.mode([5]) == 5


def phase_zscores(m):
    z = m.zscores([2, 4, 4, 4, 5, 5, 7, 9])
    ok = len(z) == 8 and close(z[0], -1.5) and close(z[-1], 2.0)
    return ok and all(close(v, 0.0) for v in m.zscores([3, 3, 3]))


PHASES = [('1', phase_mean), ('2', phase_median), ('3', phase_mode), ('4', phase_zscores)]


def main():
    results = {}
    try:
        module = load()
    except Exception:
        traceback.print_exc()
        module = None
    for name, check in PHASES:
        passed = False
        if module is not None:
            try:
                passed = bool(check(module))
            except Exception as error:
                print('phase %s error: %s: %s' % (name, type(error).__name__, error))
        results[name] = 1 if passed else 0
        print('=== Phase %s %s' % (name, 'PASSED' if passed else 'FAILED'))
    reward = {'reward': sum(results.values()) / len(results)}
    reward.update({'p:%s' % k: v for k, v in results.items()})
    with open('/logs/verifier/reward.json', 'w') as handle:
        json.dump(reward, handle)
    print(json.dumps(reward))


main()
