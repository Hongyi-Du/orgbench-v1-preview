"""OrgBench preview command line.

    python -m orgbench_preview route                         model route status (no model call)
    python -m orgbench_preview tasks [TASK_DIR ...]          list tasks (default: tasks/*)
    python -m orgbench_preview check-task TASK_DIR           Harbor oracle and nop runs of one task (no model)
    python -m orgbench_preview run --mode MODE --tasks T1 [T2 ...] --model MODEL [options]
    python -m orgbench_preview report RUN_DIR

Modes: solve, improve, joint-keep, joint-clear, joint-reset (docs/modes.md), the bureaucracy modes ladder,
rule-learning, owner-wait (docs/bureaucracy.md), org-structure: the work department alone and with the
finance and audit departments, under one budget and audit (docs/organization.md), and shed: can the organization
shed a rule book whose cost was measured (--rules, --improver-brief; docs/bureaucracy.md). Run `run --help` for
options.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from orgbench_preview import harbor_io, modes, report, route
from orgbench_preview.members import member_cli_path
from orgbench_preview.runner import ArmRun, RouteRefused, RunConfig, Runner

ROOT = Path(__file__).resolve().parent.parent


def parse_floors(values: list[str] | None) -> dict:
    floors = {}
    for value in values or []:
        path, _, gib = value.rpartition('=')
        floors[path if path.endswith(('/', '\\')) else path + '/'] = float(gib)
    return floors


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog='python -m orgbench_preview', description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    p_route = sub.add_parser('route', help='model route status')
    p_route.add_argument('--route', default=route.DEFAULT, choices=route.ROUTES)
    p_tasks = sub.add_parser('tasks', help='list tasks')
    p_tasks.add_argument('dirs', nargs='*')
    p_check = sub.add_parser('check-task', help='oracle and nop runs of one task through Harbor (no model)')
    p_check.add_argument('task')
    p_check.add_argument('--jobs', default=str(ROOT / 'jobs'))
    p_report = sub.add_parser('report', help='write and print the report of a run folder')
    p_report.add_argument('run_dir')
    p_run = sub.add_parser('run', help='run a mode')
    p_run.add_argument('--mode', required=True, choices=tuple(modes.PRESETS) + tuple(modes.ARM_MODES))
    p_run.add_argument('--tasks', nargs='+', required=True, help='task folders: the set (solve), the training set '
                       '(improve) or the stream in order (joint-*)')
    p_run.add_argument('--holdout', nargs='*', default=[], help='improve: tasks that evaluate the start and the final '
                       'harness without improving on them')
    p_run.add_argument('--model', default='claude-haiku-4-5-20251001', help='members\' model (full id)')
    p_run.add_argument('--improver-model', default='claude-opus-5-5')
    p_run.add_argument('--improver-cli', default=None, help='improver CLI: claude (default, Claude Code) or agy '
                       '(Google Antigravity CLI on the signed-in Google AI plan, through bin/agy_member.py in its '
                       'improver role: file tools in the harness only, the runner commits its edits; pass an agy model '
                       'such as gemini-4-carbon-high as --improver-model)')
    p_run.add_argument('--agent', default='org', help="'org' (OrgAgent: solo/team, harness, state switches) or any "
                       'Harbor agent name or import path (e.g. claude-code, codex, terminus-2)')
    p_run.add_argument('--members', type=int, help='members at once (default: the harness pipeline.json)')
    p_run.add_argument('--attempts', type=int, default=1, help='solve, joint-keep, joint-clear: attempts per task')
    p_run.add_argument('--generations', type=int, default=3, help='improve: generations; joint-reset: attempts per task')
    p_run.add_argument('--time-limit', type=int, help='members\' seconds per attempt (default: the task\'s)')
    p_run.add_argument('--improver-seconds', type=int, default=1500)
    p_run.add_argument('--route', default=route.DEFAULT, choices=route.ROUTES,
                       help='model route (default: subscription, the CLI\'s own login; see orgbench_preview/route.py)')
    p_run.add_argument('--effort', help='members\' effort level (CLI --effort)')
    p_run.add_argument('--harness-start', help='folder to start the harness from (default: the empty H0 template)')
    for key, values in modes.SWITCH_VALUES.items():
        p_run.add_argument('--' + key.replace('_', '-'), choices=values, help='override the mode\'s %s switch' % key)
    p_run.add_argument('--rules', default='none', help='rule book the organization starts with: none, a name under '
                       'rulebooks/ (relic-pre, relic-post, tools-first, owner-gates, ...), a folder with rules.json, or '
                       'several joined with + (plan-and-compare+strict-compare)')
    p_run.add_argument('--rule-learning', default='none', choices=modes.RULE_LEARNING, help='modes with an improver: '
                       'how it may change rules.json (none: fixed; keep; expire: rules die after --rule-expiry '
                       'generations unless renewed; tools-first)')
    p_run.add_argument('--rule-expiry', type=int, default=2, help='--rule-learning expire: generations a rule lives')
    p_run.add_argument('--owner-delay', default='0', help='seconds until the simulated owner approves a held command '
                       '(rules with approver "owner", or any approval in a one-member run), or "never"')
    p_run.add_argument('--departments', help='optional departments besides work: none, finance, audit, '
                       'finance,audit or finance=2,audit=1 (default: the harness pipeline.json; docs/organization.md)')
    p_run.add_argument('--budget', help='budget per attempt, measured and never enforced, e.g. memory_mb=2048,'
                       'cpu_sec=1800,disk_mb=1024,gpu_sec=0,tokens=5000000 (going over fails the finance check)')
    p_run.add_argument('--audit', default='off', help='audit checks in force: off, on (all), or protected-files, '
                       'report, roles (comma-separated)')
    p_run.add_argument('--protect', default='tests,test', help='paths in the working directory that the '
                       'protected-files check protects (comma-separated)')
    p_run.add_argument('--done-owner', default='none', help='a worker who owns "done": first or r1.. (writing '
                       '/orgbench/team/DONE.txt ends the attempt for every member); default none (off)')
    p_run.add_argument('--snapshot-every', type=int, default=0, help='seconds between snapshots of the working '
                       'directory\'s change against its start, for score-over-time grading afterwards (0: off)')
    p_run.add_argument('--member-compact', choices=('cli', 'off'), default='cli', help='cli (default): the member '
                       'CLI compacts its session on the token counts the route reports; off: it never compacts or '
                       'refuses requests on those counts (for routes that over-report them)')
    p_run.add_argument('--error-relaunches', type=int, default=5, help='a worker whose CLI stops with an error '
                       'before the limit is started again at most this many times (default 5)')
    p_run.add_argument('--owner-recheck', type=int, default=300, help='with --done-owner in a team: an owner that '
                       'ends its turn without DONE.txt while teammates work is asked again, at most once per this '
                       'many seconds (default 300)')
    p_run.add_argument('--keep-going', action='store_true', help='workers that end their turn before the limit are '
                       'resumed (check against the task and its tests, fix, go on) until the limit or DONE.txt, at '
                       'most once a minute; part of the run setup, not of the harness')
    p_run.add_argument('--improver-brief', help='modes with an improver: a UTF-8 text file added to the improver\'s '
                       'prompt every time (the shed mode\'s informed arm: the measured cost of the rule book)')
    p_run.add_argument('--arms', help='comparison modes: comma-separated values of the varied setting (default: the '
                       'mode\'s arms)')
    p_run.add_argument('--improve-last', action='store_true', help='also improve after the last attempt (that '
                       'version stays untested)')
    p_run.add_argument('--disk-floor', action='append', help='refuse to start an attempt when PATH has less free '
                       'space, e.g. --disk-floor C:=128 (repeatable)')
    p_run.add_argument('--exclusive', action='store_true', help='refuse to start an attempt while other Docker '
                       'containers are running')
    p_run.add_argument('--run-dir', help='output folder (default: runs/<UTC time>-<mode>)')
    p_run.add_argument('--dry', action='store_true', help='stand-in members and improver (no model); tasks and '
                       'Harbor still run')
    p_run.add_argument('--member-cli', default=None,
                       help='member CLI: claude (default, Claude Code), agy (Google Antigravity CLI on the signed-in '
                       'Google AI plan, through bin/agy_member.py; pass an agy model such as gemini-4-hydrogen-xhigh) '
                       'or a path')
    args = parser.parse_args(argv)

    if args.command == 'route':
        print(json.dumps(route.status(args.route), ensure_ascii=False))
        return 0
    if args.command == 'tasks':
        dirs = args.dirs or sorted(str(p.parent) for p in (ROOT / 'tasks').glob('*/task.toml'))
        for folder in dirs:
            info = harbor_io.task_info(folder)
            print(json.dumps({k: info[k] for k in ('id', 'name', 'agent_timeout_sec', 'verifier_timeout_sec',
                                                   'workdir', 'network_mode')}, ensure_ascii=False))
        return 0
    if args.command == 'check-task':
        stamp = time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())
        results = {}
        for agent in ('oracle', 'nop'):
            result = harbor_io.run_trial(args.task, args.jobs, '%s-%s-%s' % (Path(args.task).name, agent, stamp),
                                         agent, None)
            results[agent] = {k: result.get(k) for k in ('reward', 'phases', 'exception', 'job_dir', 'wall_seconds')}
        print(json.dumps(results, ensure_ascii=False, indent=1))
        ok = results['oracle']['reward'] not in (None, 0) and results['nop']['reward'] in (0, 0.0)
        print('oracle > 0 and nop = 0: %s' % ('yes' if ok else 'NO'))
        return 0 if ok else 1
    if args.command == 'report':
        path = report.write(args.run_dir)
        print(path.read_text(encoding='utf-8'))
        return 0

    overrides = {key: getattr(args, key) for key in modes.SWITCH_VALUES}
    run_dir = str(Path(args.run_dir).resolve()) if args.run_dir else str(ROOT / 'runs' / ('%s-%s%s' % (
        time.strftime('%Y%m%dT%H%M%SZ', time.gmtime()), args.mode, '-dry' if args.dry else '')))
    config = RunConfig(mode=args.mode, tasks=args.tasks, model=args.model, run_dir=run_dir, agent=args.agent,
                       improver_model=args.improver_model, members=args.members, attempts=args.attempts,
                       generations=args.generations, holdout=args.holdout, time_limit_sec=args.time_limit,
                       improver_seconds=args.improver_seconds, route=args.route, harness_start=args.harness_start,
                       switch_overrides=overrides, disk_floors=parse_floors(args.disk_floor),
                       exclusive=args.exclusive, improve_last=args.improve_last, effort=args.effort, dry=args.dry,
                       rules=args.rules, rule_learning=args.rule_learning, rule_expiry=args.rule_expiry,
                       owner_delay=args.owner_delay, departments=args.departments, budget=args.budget,
                       audit=args.audit, protect=args.protect, done_owner=args.done_owner,
                       snapshot_every=args.snapshot_every, member_compact=args.member_compact,
                       error_relaunches=args.error_relaunches, owner_recheck=args.owner_recheck,
                       keep_going=args.keep_going, member_cli=args.member_cli,
                       improver_brief=str(Path(args.improver_brief).resolve()) if args.improver_brief else None,
                       improver_cli=args.improver_cli)
    if args.mode == 'shed' and args.rules in (None, '', 'none'):
        parser.error('shed starts the organization with a rule book to shed: pass --rules')
    if args.arms and args.mode not in modes.ARM_MODES:
        parser.error('--arms is for the comparison modes: %s' % ', '.join(modes.ARM_MODES))
    if args.mode == 'org-structure' and not args.budget:
        parser.error('org-structure compares organizations under one budget: pass --budget')
    base = modes.ARM_MODES[args.mode]['base'] if args.mode in modes.ARM_MODES else args.mode
    claude_members = args.member_cli in (None, 'claude')
    claude_improver = base != 'solve' and args.improver_cli in (None, 'claude')
    if not args.dry and config.agent == 'org' and not claude_members:
        # a member CLI of its own (agy: the Antigravity sign-in) brings its own route; the Claude route is unused
        print('member CLI: %s' % (member_cli_path(args.member_cli) or args.member_cli), flush=True)
    if not args.dry and base != 'solve' and not claude_improver:
        print('improver CLI: %s' % (member_cli_path(args.improver_cli) or args.improver_cli), flush=True)
    if not args.dry and config.agent == 'org' and (claude_members or claude_improver):
        # Claude Code members or a Claude Code improver run on the Claude route: check it before anything runs
        status = route.status(args.route)
        if not status.get('ok'):
            print('model route not usable: %s' % json.dumps(status, ensure_ascii=False))
            return 2
    print('run folder: %s' % run_dir, flush=True)
    try:
        if args.mode in modes.ARM_MODES:
            arms = [a.strip() for a in args.arms.split(',') if a.strip()] if args.arms else None
            folder = ArmRun(config, arms).run()
        else:
            folder = Runner(config).run()
    except RouteRefused as error:
        # the route refused requests outright (401/403): the run stopped after that attempt (stopped.json)
        print('run stopped: %s' % error, flush=True)
        print('report: %s' % (Path(run_dir) / 'report.zh-CN.md').as_posix())
        return 3
    print('report: %s' % (folder / 'report.zh-CN.md').as_posix())
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
