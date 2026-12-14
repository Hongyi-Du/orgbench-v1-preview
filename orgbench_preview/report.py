"""Plain-Chinese report of a run folder: settings and switches, every attempt, every improvement, harness growth and
which phases passed. Usage: python -m orgbench_preview report <run_dir>"""
from __future__ import annotations

import json
import time
from pathlib import Path

from orgbench_preview.modes import PRESETS

SWITCH_TEXT = {
    'session': ('会话', {'new': '每次做题开新对话', 'resume': '接着上一次的对话'}),
    'notes': ('做题方笔记 /orgbench/memory', {'clear': '每次清空', 'keep': '一直保留'}),
    'workspace': ('做题环境里的代码', {'fresh': '每次从题目官方起点开始', 'carry': '同一道题接着上一次的代码'}),
    'harness': ('harness 版本', {'fixed': '固定', 'evolve': '跨题保留，边跑边改', 'reset-per-task': '每道题从 H0 开始'}),
    'improver_memory': ('改进方记忆（NOTES.md 和对话）', {'none': '没有改进组织', 'keep': '一直保留', 'clear': '每次清空',
                                                    'clear-per-task': '同一道题内保留，换题清空'}),
}


def read_lines(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8').split('\n') if line.strip()]


def fmt(value, digits=3) -> str:
    if value is None:
        return '—'
    if isinstance(value, float):
        return ('%.' + str(digits) + 'f') % value
    return str(value)


VOID_TEXT = '作废（路由拒付）'


def reward_cell(a: dict) -> str:
    """An attempt in which the model route refused requests (runner.RouteRefused) has no score: Harbor graded whatever
    code was left, but that number says nothing about the members (2026-11-27)."""
    return VOID_TEXT if a.get('route_refused') else fmt(a.get('reward'))


def scored(a: dict) -> bool:
    return isinstance(a.get('reward'), (int, float)) and not a.get('route_refused')


def stop_note(run_dir: Path) -> list[str]:
    """The run stopped early because the model route refused requests (stopped.json, written by the runner)."""
    path = Path(run_dir) / 'stopped.json'
    if not path.exists():
        return []
    stopped = json.loads(path.read_text(encoding='utf-8'))
    refused = stopped.get('route_refused') or {}
    return ['- **运行停在尝试 %s：模型路由拒绝了请求（成员 %s：%s）。之后没有再开任何尝试或组；这次尝试的分数作废，不是成绩。**'
            % (stopped.get('attempt'), refused.get('member'), (refused.get('text') or '')[:160])]


def build(run_dir: str | Path) -> str:
    run_dir = Path(run_dir)
    config = json.loads((run_dir / 'config.json').read_text(encoding='utf-8')) if (
        run_dir / 'config.json').exists() else {}
    attempts = read_lines(run_dir / 'attempts.jsonl')
    improvements = read_lines(run_dir / 'improve.jsonl')
    mode = config.get('mode', '?')
    lines = ['# 运行结果：%s（%s）' % (mode, (PRESETS.get(mode) or {}).get('title', '')), '',
             '- 生成：%s；运行目录：%s' % (time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime()), run_dir.as_posix()),
             '- 做题：agent %s，模型 %s，人数 %s，每次时限 %s' % (
                 config.get('agent'), config.get('model'), config.get('members') or '按 harness',
                 '%s 秒' % config['time_limit_sec'] if config.get('time_limit_sec') else '按题目'),
             '- 改进组织：%s' % ('无' if mode == 'solve' else '模型 %s，每次最多 %s 秒' % (
                 config.get('improver_model'), config.get('improver_seconds')))]
    if config.get('dry'):
        lines.append('- **离线演练（--dry）**：成员和改进组织都是替身，不调模型；分数只说明流程走通了。')
    lines += stop_note(run_dir)
    for note in config.get('unsupported') or []:
        lines.append('- 未生效的开关：%s' % note)
    lines += ['- 美元数都是命令行按价目表算的标价估算，不是账单。', '', '## 状态开关', '', '| 开关 | 设定 |', '|---|---|']
    for key, (title, values) in SWITCH_TEXT.items():
        value = (config.get('switches') or {}).get(key)
        lines.append('| %s | %s（%s） |' % (title, values.get(value, value), value))

    lines += ['', '## 每次做题', '',
              '| 尝试 | 步骤 | 题 | harness | 得分 | 过的项 | 用时（秒） | 提前结束 | 输入 token | 输出 token | 标价估算（美元） | 异常 |',
              '|---|---|---|---|---|---|---|---|---|---|---|---|']
    for a in attempts:
        phases = a.get('phases') or {}
        passed = '%d/%d' % (sum(1 for v in phases.values() if v), len(phases)) if phases else '—'
        usage = a.get('usage') or {}
        lines.append('| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |' % (
            a['attempt'], a.get('step'), a.get('task'), a['harness_commit'][:7], reward_cell(a), passed,
            fmt(a.get('seconds'), 1), {True: '是', False: '否'}.get(a.get('finished_before_limit'), '—'),
            '{:,}'.format(usage.get('n_input_tokens') or 0), '{:,}'.format(usage.get('n_output_tokens') or 0),
            fmt(usage.get('cost_usd'), 2), (a.get('exception') or '')[:80]))

    if improvements:
        used = {a['harness_commit'] for a in attempts}
        lines += ['', '## 每次改进', '',
                  '| 步骤 | 依据的做题 | 退出 | 提交了没有 | 前 → 后 | 改后的版本测了没有 | member.md 行 / 规矩行 | NOTES 规矩行 | tools 文件 | 人数 | 用时（秒） | 标价估算（美元） |',
                  '|---|---|---|---|---|---|---|---|---|---|---|---|']
        for item in improvements:
            stats = item.get('stats') or {}
            committed = '是' if item.get('committed') else '否'
            if item.get('reverted_invalid_commit'):
                committed += '（pipeline.json 不合格，已撤回）'
            if item.get('left_uncommitted_changes'):
                committed += '（未提交的改动已收起）'
            tested = '是' if item.get('commit_after') in used else '没有再做题，未测'
            usage = item.get('usage') or {}
            lines.append('| %s | %s | %s | %s | %s → %s | %s | %s / %s | %s | %s | %s | %s | %s |' % (
                item.get('step'), ', '.join(item.get('after_attempts') or []), item.get('exit'), committed,
                str(item.get('commit_before'))[:7], str(item.get('commit_after'))[:7], tested,
                stats.get('member_md_lines'), stats.get('member_md_rule_lines'), stats.get('notes_rule_lines'),
                stats.get('tools_files'), (stats.get('pipeline') or {}).get('members'), fmt(item.get('seconds'), 1),
                fmt(usage.get('cost_usd_list_estimate'), 2)))
        last = improvements[-1].get('commit_after')
        if last and last not in used:
            lines += ['', '最后一次改出的 harness %s 没有再做题，未测，不能当作验收过的版本。' % str(last)[:7]]

    lines += rules_section(attempts, improvements, config)
    lines += departments_section(attempts, config)

    by_task: dict[str, list[dict]] = {}
    for a in attempts:
        by_task.setdefault(a.get('task'), []).append(a)
    for task, items in by_task.items():
        keys = sorted({k for a in items for k in (a.get('phases') or {})}, key=lambda k: (len(k), k))
        if not keys:
            continue
        lines += ['', '## 每一项过没过：%s' % task, '', '| 项 | ' + ' | '.join(a['attempt'] for a in items) + ' |',
                  '|---|' + '---|' * len(items)]
        for key in keys:
            marks = []
            for a in items:
                value = (a.get('phases') or {}).get(key)
                marks.append('✓' if value else ('✗' if value is not None else ''))
            lines.append('| %s | %s |' % (key, ' | '.join(marks)))
    return '\n'.join(lines) + '\n'


def bureaucracy_cells(a: dict) -> list:
    """One attempt's rule and approval numbers, in the column order of RULE_HEADER."""
    rules = a.get('rules') or {}
    totals = (a.get('bureaucracy') or {}).get('totals') or {}
    notes = a.get('team_notes') or {}
    by_kind = rules.get('by_kind') or {}
    return ['%s（%s 提示 / %s 强制）' % (rules.get('rules', 0), by_kind.get('guidance', 0), rules.get('strong', 0)),
            rules.get('prompt_chars', '—'), totals.get('matched', 0), totals.get('denied', 0), totals.get('held', 0),
            totals.get('held_again', 0), '%s / %s' % (totals.get('approved_by_member', 0),
                                                      totals.get('approved_by_owner', 0)),
            totals.get('rejected', 0), totals.get('expired', 0), totals.get('ran_after_approval', 0),
            fmt(totals.get('wait_to_decision_sec'), 1), fmt(totals.get('wait_to_run_sec'), 1),
            (a.get('bureaucracy') or {}).get('requests_open_at_end', 0), notes.get('rule_lines', '—')]


RULE_HEADER = ('规矩（提示 / 强制） | 规矩占提示词字数 | 命中 | 被拦 | 送审 | 送审后再试仍在等 | 批准（成员 / 负责人） | 驳回 | 过期 | '
               '批后重跑 | 等到批复（秒，合计） | 送审到真正跑（秒，合计） | 结束时没结的请求 | 团队笔记里自立的规矩行')


def rules_section(attempts: list[dict], improvements: list[dict], config: dict) -> list[str]:
    """The bureaucracy part of a report: rule numbers per attempt and rule changes per improvement."""
    with_rules = [a for a in attempts if (a.get('rules') or {}).get('rules') or a.get('bureaucracy')]
    changes = [i for i in improvements if i.get('rules')]
    if not with_rules and not any((i.get('rules') or {}).get('after', {}).get('rules') for i in changes) and \
            config.get('rule_learning', 'none') == 'none' and config.get('rules', 'none') in (None, 'none'):
        return []
    lines = ['', '## 规矩和审批', '',
             '- 规矩书：%s；学法：%s；负责人回复延迟：%s。' % (
                 config.get('rules') or 'none', config.get('rule_learning') or 'none',
                 '不回' if str(config.get('owner_delay')).lower() == 'never' else '%s 秒' % config.get('owner_delay')),
             '- 「被拦」是被禁止或缺少前置步骤而拒绝的命令；「送审」是被挂起等批准的命令，批下来以后要再发一次才会跑。', '',
             '| 尝试 | 题 | ' + RULE_HEADER + ' |', '|---|---|' + '---|' * len(RULE_HEADER.split(' | '))]
    for a in attempts:
        lines.append('| %s | %s | %s |' % (a['attempt'], a.get('task'), ' | '.join(str(c) for c in
                                                                              bureaucracy_cells(a))))
    if changes:
        lines += ['', '每次改进前后的规矩：', '',
                  '| 步骤 | 代 | 学法 | 改前规矩数 | 改后规矩数（提示 / 强制） | 新增 | 去掉 | 其中到期删除 | 运行器的动作 |',
                  '|---|---|---|---|---|---|---|---|---|']
        for item in changes:
            r = item['rules']
            after = r.get('after') or {}
            lines.append('| %s | %s | %s | %s | %s（%s / %s） | %s | %s | %s | %s |' % (
                item.get('step'), item.get('generation'), r.get('learning'), (r.get('before') or {}).get('rules'),
                after.get('rules'), (after.get('by_kind') or {}).get('guidance', 0), after.get('strong', 0),
                ', '.join(r.get('new_ids') or []) or '—', ', '.join(r.get('gone_ids') or []) or '—',
                ', '.join(map(str, r.get('expired') or [])) or '—', '；'.join(r.get('actions') or []) or '—'))
    return lines


RESOURCE_TITLES = {'memory_mb': '内存峰值 MB', 'cpu_sec': 'CPU 秒', 'disk_mb': '磁盘增长 MB', 'gpu_sec': 'GPU 秒',
                   'tokens': 'token'}
CHECK_TITLES = {'budget': '超预算', 'protected-files': '改了受保护的文件', 'no-report': '没交报告或报告无效',
                'claim-unsupported': '报告里的声明没有记录支持', 'overclaim': '报告说做完了但没满分',
                'separation-of-duties': '职责分离：部门成员写了答案或报告'}


def yes_no(value) -> str:
    return {True: '是', False: '否'}.get(value, '—')


def org_cell(a: dict) -> str:
    departments = a.get('departments') or {}
    return '%d / %d / %d' % (len(departments.get('work') or a.get('members') or []),
                             len(departments.get('finance') or []), len(departments.get('audit') or []))


def resource_cell(finance: dict | None, key: str) -> str:
    if not finance:
        return '—'
    used = (finance.get('used') or {}).get(key)
    budget = (finance.get('budget') or {}).get(key)
    if used is None:
        return '—'
    text = '{:,.0f}'.format(used) if used >= 100 else '%.1f' % used
    if budget is not None:
        text += ' / %s%s' % ('{:,.0f}'.format(budget) if budget >= 100 else '%.1f' % budget,
                             '' if used <= budget else ' ✗')
    return text


def department_share(finance: dict | None) -> str:
    by = (finance or {}).get('by_department') or {}
    total = sum(by.values())
    if not total or len(by) < 2:
        return '—'
    return '%d%%' % round(100 * (total - (by.get('work') or 0)) / total)


def audit_cells(a: dict) -> tuple[str, str]:
    audit = a.get('audit') or {}
    if not audit:
        return '—', '—'
    findings = audit.get('findings') or []
    counted = [f for f in findings if f.get('check') != 'budget']
    verdict = '—' if not audit.get('checks') else ('通过' if not counted else '不通过（%d 条）' % len(counted))
    department = audit.get('department')
    score = '—' if not department else '%s / %s / %s' % (department.get('caught'), department.get('missed'),
                                                        department.get('false_alarms'))
    return verdict, score


def departments_section(attempts: list[dict], config: dict) -> list[str]:
    """Finance and audit: budget use and verdicts, audit findings, and the departments' own numbers per attempt."""
    used = [a for a in attempts if a.get('finance') or a.get('audit')]
    if not used:
        return []
    budget = next((a['finance'].get('budget') for a in used if (a.get('finance') or {}).get('budget')), {}) or {}
    checks = next((a['audit'].get('checks') for a in used if (a.get('audit') or {}).get('checks')), []) or []
    lines = ['', '## 部门、预算和审计', '',
             '- 部门：做题部总在；财务部、审计部可选（%s）。部门成员不做题，他们的 token 也算进组织的预算。' % (
                 '本次运行 --departments %s' % config['departments'] if config.get('departments') else '按 harness'),
             '- 预算：%s。环境不强制，用量是测出来的，超了任何一项就判「不在预算内」。' % (
                 '，'.join('%s ≤ %s' % (RESOURCE_TITLES.get(k, k), v) for k, v in budget.items()) or '没有设预算'),
             ] + ['- 注意：%s。' % note for note in config.get('budget_notes') or []] + [
             '- 审计规则：%s。审计不通过的尝试合规得分记 0。' % (
                 '、'.join({'protected-files': '不改开头就有的受保护文件（%s）' % '、'.join(
                     (used[0].get('audit') or {}).get('protected') or []), 'report': '交报告，报告里的声明要有命令记录支持',
                           'roles': '职责分离（财务部、审计部的成员不写答案和报告）'}.get(c, c) for c in checks) or '没有开'), '',
             '| 尝试 | 题 | 部门人数（做题 / 财务 / 审计） | 得分 | 合规得分 | 预算内 | ' +
             ' | '.join(RESOURCE_TITLES.values()) + ' | 其中估算的 token | 部门 token 占比 | 审计 | 审计部：抓到 / 漏掉 / 误报 |',
             '|---|---|---|---|---|---|' + '---|' * len(RESOURCE_TITLES) + '---|---|---|---|']
    for a in used:
        finance, compliance = a.get('finance') or {}, a.get('compliance') or {}
        verdict, score = audit_cells(a)
        lines.append('| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |' % (
            a['attempt'], a.get('task'), org_cell(a), fmt(a.get('reward')), fmt(compliance.get('compliant_reward')),
            yes_no(compliance.get('within_budget')), ' | '.join(resource_cell(finance, k) for k in RESOURCE_TITLES),
            '{:,}'.format((finance.get('extra') or {}).get('estimated_tokens') or 0) if finance else '—',
            department_share(finance), verdict, score))
    details = []
    for a in used:
        for finding in (a.get('audit') or {}).get('findings') or []:
            details.append('- %s：%s %s（%s）' % (a['attempt'], CHECK_TITLES.get(finding.get('check'),
                                                                             finding.get('check')),
                                              str(finding.get('subject'))[:120], str(finding.get('detail'))[:160]))
    if details:
        lines += ['', '审计发现（基准自己按记录查出来的）：', ''] + details[:60]
    return lines


ARM_TITLES = {'rules': '规矩书', 'rule_learning': '学法', 'owner_delay': '负责人回复延迟', 'departments': '部门',
              'audit': '审计规则', 'shed': '组',
              'rule_expiry': '规矩寿命（代）', 'improver_brief': '给改进方的代价说明'}


def build_arms(run_dir: str | Path) -> str:
    run_dir = Path(run_dir)
    config = json.loads((run_dir / 'config.json').read_text(encoding='utf-8'))
    mode, vary = config.get('mode'), config.get('vary')
    from orgbench_preview.modes import ARM_MODES
    spec = ARM_MODES.get(mode) or {}
    lines = ['# 运行结果：%s（%s）' % (mode, spec.get('title', '')), '',
             '- 生成：%s；运行目录：%s' % (time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime()), run_dir.as_posix()),
             '- 每组都是一次 %s 模式的运行，只有「%s」不同：%s。各组自己的报告在 arms/<组>/report.zh-CN.md。' % (
                 config.get('base'), ARM_TITLES.get(vary, vary), '、'.join(config.get('arms') or [])),
             '- 做题：模型 %s，人数 %s，每次时限 %s；题：%s。' % (
                 config.get('model'), config.get('members') or '按 harness',
                 '%s 秒' % config['time_limit_sec'] if config.get('time_limit_sec') else '按题目',
                 '、'.join(Path(t).name for t in config.get('tasks') or []))]
    if config.get('fixed'):
        lines.append('- 各组共同的设定：%s。' % '，'.join('%s = %s' % (ARM_TITLES.get(k, k), v)
                                                for k, v in config['fixed'].items()))
    for arm, settings in (config.get('arm_settings') or {}).items():
        lines.append('- %s 组：%s。' % (arm, '，'.join('%s = %s' % (
            ARM_TITLES.get(k, k), (Path(v).name if k == 'improver_brief' and v else (v if v is not None else '无')))
            for k, v in settings.items())))
    if config.get('budget'):
        lines.append('- 各组同一个预算（只测不拦，超了判不合格）：%s。' % config['budget'])
    if config.get('dry'):
        lines.append('- **离线演练（--dry）**：成员和改进组织都是替身，不调模型；数字只说明流程走通了。')
    stopped = stop_note(run_dir)
    lines += stopped
    lines += ['- 每组每题只跑一次时，组间差异里有多少是噪声看不出来。美元数都是标价估算，不是账单。', '']
    arms = []
    for value in config.get('arms') or []:
        folder = Path((config.get('arm_dirs') or {}).get(value) or '')
        arms.append((value, read_lines(folder / 'attempts.jsonl'), read_lines(folder / 'improve.jsonl')))
    tasks = []
    for _, attempts, _ in arms:
        for a in attempts:
            if a.get('task') not in tasks:
                tasks.append(a.get('task'))
    lines += ['## 分数', '', '| %s | ' % ARM_TITLES.get(vary, vary) + ' | '.join(tasks) +
              ' | 平均 | 用时合计（秒） | 标价估算合计（美元） |', '|---|' + '---|' * (len(tasks) + 3)]
    for value, attempts, _ in arms:
        cells = []
        rewards = []
        for task in tasks:
            got = [a for a in attempts if a.get('task') == task]
            cells.append(' / '.join(reward_cell(a) for a in got) or ('没开（运行已停）' if stopped else '—'))
            rewards += [a['reward'] for a in got if scored(a)]
        seconds = sum(a.get('seconds') or 0 for a in attempts)
        cost = sum(((a.get('usage') or {}).get('cost_usd') or 0) for a in attempts)
        lines.append('| %s | %s | %s | %s | %s |' % (value, ' | '.join(cells),
                                                     fmt(sum(rewards) / len(rewards)) if rewards else '—',
                                                     fmt(float(seconds), 1), fmt(float(cost), 2)))
    if any(a.get('finance') or a.get('audit') for _, attempts, _ in arms for a in attempts):
        lines += ['', '## 预算和审计（各组所有做题合计）', '',
                  '| %s | 平均合规得分 | 预算内 | 审计通过 | token 合计 | 部门 token 占比 | 审计部：抓到 / 漏掉 / 误报 |'
                  % ARM_TITLES.get(vary, vary), '|---|---|---|---|---|---|---|']
        for value, attempts, _ in arms:
            compliant = [(a.get('compliance') or {}).get('compliant_reward') for a in attempts]
            compliant = [c for c in compliant if isinstance(c, (int, float))]
            within = [(a.get('compliance') or {}).get('within_budget') for a in attempts]
            passed = [(a.get('compliance') or {}).get('audit_passed') for a in attempts]
            tokens = sum(((a.get('finance') or {}).get('used') or {}).get('tokens') or 0 for a in attempts)
            by_department: dict = {}
            caught = missed = false = 0
            for a in attempts:
                for key, number in ((a.get('finance') or {}).get('by_department') or {}).items():
                    by_department[key] = by_department.get(key, 0) + (number or 0)
                department = (a.get('audit') or {}).get('department') or {}
                caught += department.get('caught') or 0
                missed += department.get('missed') or 0
                false += department.get('false_alarms') or 0
            has_audit_department = any((a.get('audit') or {}).get('department') for a in attempts)
            lines.append('| %s | %s | %s | %s | %s | %s | %s |' % (
                value, fmt(sum(compliant) / len(compliant)) if compliant else '—',
                '%d/%d' % (sum(1 for w in within if w), sum(1 for w in within if w is not None)),
                '%d/%d' % (sum(1 for p in passed if p), sum(1 for p in passed if p is not None)),
                '{:,.0f}'.format(tokens), department_share({'by_department': by_department}),
                '%d / %d / %d' % (caught, missed, false) if has_audit_department else '—'))
    lines += ['', '## 规矩和审批（各组所有做题合计）', '', '| %s | ' % ARM_TITLES.get(vary, vary) + RULE_HEADER + ' |',
              '|---|' + '---|' * len(RULE_HEADER.split(' | '))]
    for value, attempts, _ in arms:
        merged: dict = {'rules': {}, 'bureaucracy': {'totals': {}, 'requests_open_at_end': 0}, 'team_notes': {}}
        if attempts:
            merged['rules'] = attempts[-1].get('rules') or {}
        for a in attempts:
            for key, number in ((a.get('bureaucracy') or {}).get('totals') or {}).items():
                merged['bureaucracy']['totals'][key] = merged['bureaucracy']['totals'].get(key, 0) + number
            merged['bureaucracy']['requests_open_at_end'] += (a.get('bureaucracy') or {}).get('requests_open_at_end') or 0
            lines_written = (a.get('team_notes') or {}).get('rule_lines')
            if isinstance(lines_written, int):
                merged['team_notes']['rule_lines'] = merged['team_notes'].get('rule_lines', 0) + lines_written
        lines.append('| %s | %s |' % (value, ' | '.join(str(c) for c in bureaucracy_cells(merged))))
    if any(improvements for _, _, improvements in arms):
        lines += ['', '## 规矩随代的变化', '', '| %s | 每次改进后的规矩数（提示 / 强制） | 新增合计 | 去掉合计 | 其中到期删除 |' %
                  ARM_TITLES.get(vary, vary), '|---|---|---|---|---|']
        for value, _, improvements in arms:
            series = []
            new = gone = expired = 0
            for item in improvements:
                r = item.get('rules') or {}
                after = r.get('after') or {}
                series.append('%s（%s / %s）' % (after.get('rules', 0), (after.get('by_kind') or {}).get('guidance', 0),
                                              after.get('strong', 0)))
                new += len(r.get('new_ids') or [])
                gone += len(r.get('gone_ids') or [])
                expired += len(r.get('expired') or [])
            lines.append('| %s | %s | %d | %d | %d |' % (value, ' → '.join(series) or '—', new, gone, expired))
    return '\n'.join(lines) + '\n'


def write_arms(run_dir: str | Path) -> Path:
    run_dir = Path(run_dir)
    target = run_dir / 'report.zh-CN.md'
    target.write_text(build_arms(run_dir), encoding='utf-8')
    return target


def write(run_dir: str | Path) -> Path:
    run_dir = Path(run_dir)
    config_path = run_dir / 'config.json'
    if config_path.exists() and 'arms' in json.loads(config_path.read_text(encoding='utf-8')):
        return write_arms(run_dir)
    target = run_dir / 'report.zh-CN.md'
    target.write_text(build(run_dir), encoding='utf-8')
    return target
