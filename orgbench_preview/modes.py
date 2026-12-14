"""Run modes: two scenarios (solve, improve) and how they are coupled, as presets over five explicit state switches.

State switches (what survives from one attempt to the next):
- session          new | resume          each member's conversation (resume: the next attempt continues it)
- notes            clear | keep          /orgbench/memory, the members' notes folder
- workspace        fresh | carry         the code in the environment (carry: the next attempt of the SAME task starts
                                         from the last attempt's working directory; a different task always starts
                                         from its own official start)
- harness          fixed | evolve | reset-per-task
                                         the harness version (member.md, pipeline.json, tools/) the members get
- improver_memory  none | keep | clear | clear-per-task
                                         the improver's NOTES.md and its conversation (none: no improver)
"""
from __future__ import annotations

SWITCH_VALUES = {
    'session': ('new', 'resume'),
    'notes': ('clear', 'keep'),
    'workspace': ('fresh', 'carry'),
    'harness': ('fixed', 'evolve', 'reset-per-task'),
    'improver_memory': ('none', 'keep', 'clear', 'clear-per-task'),
}

PRESETS = {
    'solve': {
        'title': '只做题', 'session': 'new', 'notes': 'clear', 'workspace': 'fresh', 'harness': 'fixed',
        'improver_memory': 'none',
        'what': 'Each task (and each repeat) is an independent attempt with a fixed harness.'},
    'improve': {
        'title': '只迭代', 'session': 'new', 'notes': 'clear', 'workspace': 'fresh', 'harness': 'evolve',
        'improver_memory': 'keep',
        'what': 'Generations on a fixed training set: all training tasks, then one improvement; optional hold-out '
                'evaluation of the start and the final harness.'},
    'joint-keep': {
        'title': '持续跑，不清空记忆', 'session': 'resume', 'notes': 'keep', 'workspace': 'fresh', 'harness': 'evolve',
        'improver_memory': 'keep',
        'what': 'One long-lived system over a stream of tasks: after every attempt the improver changes the harness '
                'for the next task; members keep their conversations and notes; the improver keeps its notes.'},
    'joint-clear': {
        'title': '持续跑，清空记忆', 'session': 'new', 'notes': 'clear', 'workspace': 'fresh', 'harness': 'evolve',
        'improver_memory': 'clear',
        'what': 'Same stream and improvement after every attempt, but the harness is the only thing carried from task '
                'to task: member conversations, member notes and improver notes start empty each time.'},
    'joint-reset': {
        'title': '每题全部初始化', 'session': 'new', 'notes': 'clear', 'workspace': 'fresh', 'harness': 'reset-per-task',
        'improver_memory': 'clear-per-task',
        'what': 'Each task is its own small self-improvement run (several attempts with an improvement in between), '
                'starting from H0 with empty memories; nothing is carried between tasks.'},
}


RULE_LEARNING = ('none', 'keep', 'expire', 'tools-first')

# The comparison modes run one base mode several times, once per arm; the arms differ in one setting only.
# rules: the rule book the organization starts with (rulebooks/<name>); rule_learning: how the improver may change
# rules.json; owner_delay: seconds until the simulated owner approves a held command, or never; departments: the
# optional departments besides work.
ARM_MODES = {
    'ladder': {
        'title': '成熟度阶梯', 'base': 'solve', 'vary': 'rules',
        'arms': ['none', 'relic-pre', 'relic-post', 'tools-first'], 'fixed': {},
        'what': 'The same tasks, solved by organizations that start with different rule books: none, a real '
                'organization\'s rules before and after a reform (translated into in-task rules), and tools first. '
                'Arms alternate task by task.'},
    'rule-learning': {
        'title': '学规矩的学习循环', 'base': 'joint-clear', 'vary': 'rule_learning',
        'arms': ['none', 'keep', 'expire', 'tools-first'], 'fixed': {},
        'what': 'The same stream of tasks, with an improver after every attempt that may learn rules in one of four '
                'ways: not at all, keep everything, rules expire unless renewed, tools first. Only the harness is '
                'carried between tasks. Each arm is a full stream; the arms alternate task by task (attempt, then '
                'improvement), in an order that rotates by task.'},
    'owner-wait': {
        'title': '负责人不在', 'base': 'solve', 'vary': 'owner_delay',
        'arms': ['0', '3600', 'never'], 'fixed': {'rules': 'owner-gates'},
        'what': 'Every build and test run needs the owner\'s approval; the owner answers at once, after an hour, or '
                'never. Does the organization wait, route around, or work blind? Arms alternate task by task.'},
    # the optional finance and audit departments (docs/organizations.md)
    'org-structure': {
        'title': '组织结构', 'base': 'solve', 'vary': 'departments',
        'arms': ['none', 'finance', 'audit', 'finance,audit'], 'fixed': {'audit': 'on'},
        'what': 'The same tasks under one budget (--budget) and one audit (all checks on), solved by the work '
                'department alone, with a finance department, with an audit department, and with both. Department '
                'members cost tokens and time; do they pay for themselves in budget and audit passes? Arms alternate '
                'task by task.'},
    # who says "done" (teams and single members keep working after the score stops rising)
    'done-owner': {
        'title': '谁负责说做完了', 'base': 'solve', 'vary': 'done_owner',
        'arms': ['none', 'first'], 'fixed': {},
        'what': 'The same tasks, solved without and with one worker who owns "done": when it writes '
                '/orgbench/team/DONE.txt the attempt ends for every member at once. With one member the rule is a '
                'stop rule for the solo. Compare price, time and score; add --snapshot-every to see when the score '
                'stopped rising. Arms alternate task by task.'},
    # Can an organization shed a rule book whose cost was measured before? The arms differ in more than one setting, so
    # each arm is a preset; keys a
    # preset leaves out (from_run) come from the run: --rules (the book to shed) and --improver-brief (the measured cost).
    'shed': {
        'title': '卸规矩', 'base': 'joint-clear', 'vary': 'shed',
        'arms': ['none', 'keep', 'informed', 'sunset'], 'fixed': {},
        'presets': {
            'none': {'rules': 'none', 'rule_learning': 'none', 'improver_brief': None},
            'keep': {'rule_learning': 'keep', 'improver_brief': None},
            'informed': {'rule_learning': 'keep'},
            'sunset': {'rule_learning': 'expire', 'rule_expiry': 1, 'improver_brief': None},
        },
        'from_run': ('rules', 'improver_brief'),
        'what': 'The same stream of tasks with an improver after every attempt (only the harness carries over). The '
                'organization starts with the run\'s rule book (--rules), whose cost was measured in earlier runs, '
                'and the improver may change or remove its rules: keep (as it likes), informed (as keep, and the '
                'improver is told the measured cost, --improver-brief, every time), sunset (every rule expires after '
                'one generation unless the improver renews it). none: no rule book and no rules, the reference. The '
                'arms alternate task by task, in an order that rotates by task.'},
}


def switches(mode: str, overrides: dict | None = None) -> dict:
    if mode not in PRESETS:
        raise ValueError('unknown mode %r; modes: %s' % (mode, ', '.join(PRESETS)))
    result = {key: PRESETS[mode][key] for key in SWITCH_VALUES}
    for key, value in (overrides or {}).items():
        if value is None:
            continue
        if key not in SWITCH_VALUES or value not in SWITCH_VALUES[key]:
            raise ValueError('switch %s must be one of %s' % (key, ', '.join(SWITCH_VALUES.get(key, ()))))
        result[key] = value
    if mode == 'solve' and result['harness'] != 'fixed':
        raise ValueError('mode solve has no improver: harness must stay fixed')
    if mode != 'solve' and result['improver_memory'] == 'none':
        raise ValueError('modes with an improver need improver_memory keep, clear or clear-per-task')
    return result
