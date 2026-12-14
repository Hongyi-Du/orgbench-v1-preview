"""The part list comes from the statement alone: the checks that refuse names, quotes and headings it does not contain."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / ('%s.py' % name))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


part_list = load('part_list')

STATEMENT = """You are working in `/workspace/demo`.

---

# Proposal: Renewal windows

## Motivation

Operators want control over renewals.

## Proposed API

Add a new `renewal` block to `CertificateSpec` with two child fields: `policy` and `windows`.

```yaml
# not a heading
spec: {}
```

## Controller logic

Keep the existing behavior and find a \\_renewalTime\\_ which fits in the **window**. Invalid zones set a condition.

## Documentation

Document guidance about rate limits for many Certificates.
"""


def answer():
    return {'parts': [
        {'title': 'Renewal fields', 'does': 'Adds the `renewal` block with `policy` and `windows` to CertificateSpec.',
         'sections': ['Proposed API'], 'quotes': ['with two child fields: policy and windows']},
        {'title': 'Window computation', 'does': 'Finds a renewalTime that fits in a window.',
         'sections': ['Controller logic'], 'quotes': ['find a renewalTime which fits in the window']},
        {'title': 'Conditions', 'does': 'Reports invalid zones as a condition.',
         'sections': ['Controller logic'], 'quotes': ['Invalid zones set a condition.']},
        {'title': 'Guidance', 'does': 'Documents rate limits for many Certificates.',
         'sections': ['Documentation'], 'quotes': ['Document guidance about rate limits']}],
        'background': ['Proposal: Renewal windows', 'Motivation']}


class CheckTests(unittest.TestCase):
    def problems(self, change):
        data = answer()
        change(data)
        return part_list.check_parts(data, STATEMENT)

    def test_headings_skip_the_opening_and_code(self):
        self.assertEqual(part_list.headings(STATEMENT), ['Proposal: Renewal windows', 'Motivation', 'Proposed API',
                                                         'Controller logic', 'Documentation'])

    def test_a_grounded_list_is_accepted(self):
        self.assertEqual(self.problems(lambda d: None), [])

    def test_names_that_are_not_in_the_statement_are_refused(self):
        for text in ('Adds pkg/controller/window.go.', 'Adds `computeNextWindow`.', 'Adds the renewalWindows helper.',
                     'Adds the --renewal-window option.', 'Adds next_window to the API.'):
            found = self.problems(lambda d, text=text: d['parts'][0].update(does=text))
            self.assertTrue(any('does not stand in the proposal' in p for p in found), (text, found))

    def test_quotes_and_headings_must_be_the_statements_own(self):
        self.assertTrue(any('does not contain the quote' in p for p in self.problems(
            lambda d: d['parts'][1].update(quotes=['find the best window for every certificate']))))
        self.assertTrue(any('fewer than five words' in p for p in self.problems(
            lambda d: d['parts'][1].update(quotes=['fits in the window']))))
        self.assertTrue(any('no heading of the proposal reads' in p for p in self.problems(
            lambda d: d['parts'][1].update(sections=['Scheduler']))))

    def test_a_heading_may_begin_with_an_issue_number(self):
        # cpython_4 and datafusion_2 have headings such as "### #8217: Alternative Solutions"; four rounds were refused
        # on 2026-12-11 because the signs were dropped from the answer only
        statement = STATEMENT + '\n### #8217: Alternative Solutions\n\nNone.\n'
        for text in ('#8217: Alternative Solutions', '### #8217: Alternative Solutions', '8217: Alternative Solutions'):
            data = answer()
            data['background'].append(text)
            self.assertEqual(part_list.check_parts(data, statement), [], text)

    def test_every_heading_is_used_or_background(self):
        self.assertTrue(any('Motivation' in p and 'in no part' in p for p in self.problems(
            lambda d: d.update(background=['Proposal: Renewal windows']))))

    def test_no_order_and_no_reference_to_other_parts(self):
        for text in ('First adds the fields.', 'Uses the fields of part 1.', 'Builds on the previous part.'):
            self.assertTrue(any('gives an order' in p for p in self.problems(
                lambda d, text=text: d['parts'][2].update(does=text))), text)

    def test_number_of_parts_and_length(self):
        self.assertTrue(any('3 parts' in p for p in self.problems(lambda d: d['parts'].pop())))
        self.assertTrue(any('words; at most 25' in p for p in self.problems(
            lambda d: d['parts'][0].update(does='word ' * 29))))

    def test_a_hyphen_inside_a_word_is_no_option(self):
        self.assertEqual(part_list.code_names('Stays 3.8-compatible and opt-in; adds --json-into and (-x).'),
                         ['--json-into', '-x'])


class OutputTests(unittest.TestCase):
    def test_the_statement_stays_as_it_is(self):
        text = part_list.converted_statement(STATEMENT, answer()['parts'])
        self.assertTrue(text.startswith(STATEMENT.rstrip('\n')))
        self.assertIn('following 4 parts', text)
        self.assertIn('\n2. **Window computation**: Finds a renewalTime that fits in a window.\n', text)

    def test_last_json_object_of_a_reply(self):
        self.assertEqual(part_list.last_json('Here: {"a": 1}\n```json\n{"parts": [{"b": 2}]}\n```'),
                         {'parts': [{'b': 2}]})
        with self.assertRaises(ValueError):
            part_list.last_json('no object')

    def test_write_list_opens_only_the_statement_and_repairs(self):
        # a stand-in model: the first answer has a name the statement lacks, the second is clean
        bad = answer()
        bad['parts'][0]['does'] = 'Adds `WindowPlanner`.'
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            task = tmp / 'tasks' / 'demo_1'
            (task / 'solution').mkdir(parents=True)
            (task / 'instruction.md').write_text(STATEMENT, encoding='utf-8')
            (task / 'solution' / 'solution.patch').write_text('secret', encoding='utf-8')
            cli = tmp / 'cli.py'
            cli.write_text(
                'import json, os, sys\n'
                'sys.stdin.buffer.read()\n'
                'assert os.listdir(".") == ["statement.md"], os.listdir(".")\n'
                'replies = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "replies.json")))\n'
                'print(json.dumps({"type": "result", "is_error": False, "total_cost_usd": 0.1,\n'
                '                  "result": json.dumps(replies["--resume" in sys.argv])}))\n', encoding='utf-8')
            (tmp / 'replies.json').write_text(json.dumps([bad, answer()]), encoding='utf-8')
            record = part_list.write_list(task, tmp / 'out', cli, 'stand-in', 2)
            self.assertTrue(record['accepted'], record)
            self.assertEqual(len(record['rounds']), 2)
            self.assertIn('WindowPlanner', record['rounds'][0]['problems'][0])
            parts = json.loads((tmp / 'out' / 'demo_1' / 'parts.json').read_text(encoding='utf-8'))
            self.assertEqual(len(parts['parts']), 4)


if __name__ == '__main__':
    unittest.main()
