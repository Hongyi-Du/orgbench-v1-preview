"""Grader of toy-text: one phase per function; reward = phases passed / 4."""
import importlib.util
import json
import traceback


def load():
    spec = importlib.util.spec_from_file_location('textkit_under_test', '/app/textkit.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def phase_count(m):
    return m.word_count("It's a test, a TEST!") == 5 and m.word_count('') == 0 and m.word_count('one') == 1


def phase_top(m):
    text = 'b a c a b a d'
    return m.top_words(text, 2) == [('a', 3), ('b', 2)] and m.top_words('x y', 5) == [('x', 1), ('y', 1)]


def phase_reverse(m):
    return m.reverse_words('Hello,  big World') == 'World big Hello' and m.reverse_words('') == ''


def phase_pangram(m):
    return (m.is_pangram('The quick brown fox jumps over the lazy dog') is True
            and m.is_pangram('Hello world') is False)


PHASES = [('1', phase_count), ('2', phase_top), ('3', phase_reverse), ('4', phase_pangram)]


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
