"""Tell Harbor the share of the tests that pass, beside the all-or-nothing reward of a SWE-Marathon task.

scripts/port_swe_marathon.py copies this file into a ported task as tests/orgbench_reward.py. The task's own grader
(tests/upstream_test.sh, unchanged) runs first and leaves metrics.json and reward.txt; this program writes reward.json,
which Harbor reads instead of reward.txt:

  reward, pass_rate  partial_score of the task's grader (passed / all counted tests);
  resolved           the task's own reward: 1 when every test passes;
  compiled           0 when no test ran at all (the build failed, or the service did not start);
  tests, passed      the counts behind the share.
"""
import json
import sys
from pathlib import Path


def number(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def reward(metrics, resolved=0.0):
    """reward.json's content from the grader's metrics; `resolved` is its reward.txt, which some graders do not repeat
    in the metrics. Every grader names its counts in its own way."""
    first = lambda *names: next((number(metrics[n]) for n in names if number(metrics.get(n))), 0.0)
    passed = first('passed', 'tests_passed', 'total_passed') or first('new_passed') + first('regression_passed')
    ran = (first('tests_total', 'total', 'total_tests') or first('new_total') + first('regression_total')
           or passed + first('failed'))
    share = min(1.0, first('partial_score'))
    return {'reward': round(share, 6), 'pass_rate': round(share, 6), 'resolved': float(max(first('reward'), resolved) >= 1),
            'compiled': float(ran > 0), 'tests': max(ran, first('min_passed_for_reward')), 'passed': passed}


def main(logs):
    try:
        metrics = json.loads((logs / 'metrics.json').read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        metrics = {}
        print('no metrics of the grader: %s' % error)
    try:
        resolved = float((logs / 'reward.txt').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        resolved = 0.0
    result = reward(metrics, resolved)
    (logs / 'reward.json').write_text(json.dumps(result) + '\n', encoding='utf-8')
    print(json.dumps(result))


if __name__ == '__main__':
    main(Path(sys.argv[1] if len(sys.argv) > 1 else '/logs/verifier'))
