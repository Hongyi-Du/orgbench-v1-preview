"""Finance: the organization's budget, and the meters that measure what it uses.

A budget (run option --budget, e.g. "memory_mb=2048,cpu_sec=1800,disk_mb=1024,tokens=5000000") limits these resources
for one attempt:
- memory_mb  peak working-set memory of the task environment: the container cgroup's memory.current minus its
             inactive file cache (what `docker stats` shows), sampled every few seconds
- cpu_sec    CPU time used in the task environment since the first sample (cgroup cpu.stat usage_usec)
- disk_mb    peak growth of the disk used under the working directory, /tmp, /orgbench, /home and /root since the
             first sample (du, sampled less often)
- gpu_sec    GPU busy time (nvidia-smi utilization x sampling interval); 0 where there is no GPU
- tokens     every token the members processed: input, cache writes, cache reads and output, from their streams
             (orgbench_preview.members.StreamTally; a conversation step still running counts an estimate that is low)

Nothing enforces a budget. The environment keeps the size its task gives it; nothing is killed or throttled when a
budget line is passed. The organization has to keep itself within budget. The meters only measure, and the finance
verdict at the end says, per resource, whether usage stayed within the budget. Peaks shorter than the sampling interval
can be missed; the raw cgroup peak (memory.peak, file cache included) is kept as an upper bound.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

RESOURCES = ('memory_mb', 'cpu_sec', 'disk_mb', 'gpu_sec', 'tokens')
TITLES = {'memory_mb': '内存峰值（MB）', 'cpu_sec': 'CPU 时间（秒）', 'disk_mb': '磁盘增长峰值（MB）',
          'gpu_sec': 'GPU 时间（秒）', 'tokens': 'token'}
NAMES = {'memory_mb': 'peak memory of the task environment (MB, working set)',
         'cpu_sec': 'CPU time in the task environment (seconds, all processes)',
         'disk_mb': 'disk growth under the working directory, /tmp, /orgbench and the home folders (MB)',
         'gpu_sec': 'GPU time (seconds)',
         'tokens': 'tokens processed by all members of the organization (input, cache, output)'}
DEFAULT_DIRS = ('/tmp', '/orgbench', '/home', '/root')


def parse_budget(text: str | dict | None) -> dict:
    """'memory_mb=2048,cpu_sec=1800' (or a dict) -> {'memory_mb': 2048.0, ...}. Empty -> {} (no budget)."""
    if not text or (isinstance(text, str) and text.strip().lower() in ('none', 'off')):
        return {}
    items = text.items() if isinstance(text, dict) else (
        part.split('=', 1) for part in str(text).replace(';', ',').split(',') if part.strip())
    budget = {}
    for item in items:
        if len(item) != 2:
            raise ValueError('budget items look like memory_mb=2048 (got %r)' % '='.join(item))
        key, value = item
        key = str(key).strip()
        if key not in RESOURCES:
            raise ValueError('unknown budget resource %r (known: %s)' % (key, ', '.join(RESOURCES)))
        number = float(value)
        if number < 0:
            raise ValueError('budget %s must be >= 0' % key)
        budget[key] = number
    return budget


def meter_dirs(workdir: str) -> list[str]:
    dirs = [workdir.rstrip('/') or '/']
    for folder in DEFAULT_DIRS:
        if not any(folder == d or folder.startswith(d + '/') for d in dirs):
            dirs.append(folder)
    return dirs


def meter_script(dirs: list[str], disk: bool = True) -> str:
    """Shell for root in the task environment: one line 'orgbench-meter <current> <peak> <inactive_file> <cpu_usec>
    <disk_kb> <gpu_util_sum>' (cgroup v2, else v1; -1 where a figure is missing or, with disk=False, not taken).
    The trailing slash makes du follow a working directory that is a symlink (the large tasks' /app)."""
    paths = ' '.join('"%s/"' % d.rstrip('/') for d in dirs)
    disk_part = ('disk=$(du -sk %s 2>/dev/null | awk \'{s+=$1} END {print s+0}\'); ' % paths) if disk else 'disk=-1; '
    return ('cg=/sys/fs/cgroup; '
            'if [ -f $cg/memory.current ]; then cur=$(cat $cg/memory.current); '
            'peak=$(cat $cg/memory.peak 2>/dev/null || echo -1); '
            'inact=$(awk \'$1=="inactive_file"{print $2}\' $cg/memory.stat 2>/dev/null); '
            'cpu=$(awk \'$1=="usage_usec"{print $2}\' $cg/cpu.stat 2>/dev/null); '
            'else cur=$(cat $cg/memory/memory.usage_in_bytes 2>/dev/null || echo -1); '
            'peak=$(cat $cg/memory/memory.max_usage_in_bytes 2>/dev/null || echo -1); '
            'inact=$(awk \'$1=="total_inactive_file"{print $2}\' $cg/memory/memory.stat 2>/dev/null); '
            'cpu=$(( $(cat $cg/cpuacct/cpuacct.usage 2>/dev/null || echo 0) / 1000 )); fi; '
            + disk_part +
            'gpu=$(nvidia-smi --query-gpu=utilization.gpu --format=csv,noheader,nounits 2>/dev/null '
            '| awk \'{s+=$1} END {print s+0}\'); '
            'echo "orgbench-meter ${cur:--1} ${peak:--1} ${inact:-0} ${cpu:--1} ${disk:--1} ${gpu:-0}"')


def parse_sample(text: str) -> dict | None:
    for line in (text or '').splitlines():
        if line.startswith('orgbench-meter '):
            parts = line.split()[1:]
            try:
                cur, peak, inact, cpu, disk, gpu = (float(p) for p in parts[:6])
            except ValueError:
                return None
            return {'memory_bytes': cur, 'memory_peak_bytes': peak, 'inactive_file_bytes': inact,
                    'cpu_usec': cpu, 'disk_kb': disk, 'gpu_util': gpu}
    return None


class Meter:
    """Usage of one attempt, updated from samples of the environment and the members' token counts."""

    def __init__(self, budget: dict, interval: float, log_path: Path | None = None, clock=time.time):
        self.budget = dict(budget)
        self.interval = interval
        self.log_path = Path(log_path) if log_path else None
        self.clock = clock
        self.base = {'cpu_usec': None, 'disk_kb': None}     # first good sample of each: the baselines
        self.used = {key: 0.0 for key in RESOURCES}
        self.extra = {'memory_peak_raw_mb': None, 'samples': 0, 'failed_samples': 0, 'cgroup': None,
                      'estimated_tokens': 0, 'unfinished_launches': 0}
        self.last_at = None

    def add(self, sample: dict | None, tokens: dict | None = None) -> dict:
        now = self.clock()
        if sample is None:
            self.extra['failed_samples'] += 1
        else:
            self.extra['samples'] += 1
            if self.extra['cgroup'] is None:
                self.extra['cgroup'] = 'ok' if sample['memory_bytes'] >= 0 else 'missing'
            if sample['memory_bytes'] >= 0:
                working = max(0.0, sample['memory_bytes'] - max(0.0, sample['inactive_file_bytes']))
                self.used['memory_mb'] = max(self.used['memory_mb'], working / 2 ** 20)
            if sample['memory_peak_bytes'] >= 0:
                self.extra['memory_peak_raw_mb'] = round(sample['memory_peak_bytes'] / 2 ** 20, 1)
            if sample['cpu_usec'] >= 0:
                if self.base['cpu_usec'] is None:
                    self.base['cpu_usec'] = sample['cpu_usec']
                self.used['cpu_sec'] = max(self.used['cpu_sec'], (sample['cpu_usec'] - self.base['cpu_usec']) / 1e6)
            if sample['disk_kb'] >= 0:
                if self.base['disk_kb'] is None:
                    self.base['disk_kb'] = sample['disk_kb']
                self.used['disk_mb'] = max(self.used['disk_mb'], (sample['disk_kb'] - self.base['disk_kb']) / 1024)
            if self.last_at is not None and sample['gpu_util'] > 0:
                self.used['gpu_sec'] += sample['gpu_util'] / 100.0 * (now - self.last_at)
            self.last_at = now
        if tokens:
            self.set_tokens(tokens)
        snapshot = self.snapshot()
        if self.log_path:
            with self.log_path.open('a', encoding='utf-8') as handle:
                handle.write(json.dumps(dict(snapshot, at=round(now, 3)), ensure_ascii=False) + '\n')
        return snapshot

    def set_tokens(self, tokens: dict) -> None:
        """Token totals (StreamTally.totals() or members.stream_usage())."""
        self.used['tokens'] = float(tokens.get('total_tokens') or sum(int(tokens.get(k) or 0) for k in (
            'input_tokens', 'output_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens')))
        self.extra['estimated_tokens'] = int(tokens.get('estimated_tokens') or 0)
        self.extra['unfinished_launches'] = int(tokens.get('unfinished_launches') or 0)

    def snapshot(self) -> dict:
        used = {k: round(v, 3) for k, v in self.used.items()}
        return {'used': used, 'budget': dict(self.budget), 'verdict': verdict(self.budget, used),
                'extra': dict(self.extra)}

    def text(self) -> str:
        """What the `usage` tool shows a member."""
        snap = self.snapshot()
        lines = ['Usage of this attempt so far (the environment does not enforce the budget; going over any line fails '
                 'the finance check at the end):']
        for key in RESOURCES:
            used = snap['used'][key]
            if key in self.budget:
                limit = self.budget[key]
                share = ' (%d%% of budget)' % round(100 * used / limit) if limit else ''
                lines.append('- %s: %s of %s%s' % (key, fmt_number(used), fmt_number(limit), share))
            elif key != 'gpu_sec' or used:
                lines.append('- %s: %s (no budget)' % (key, fmt_number(used)))
        if self.extra['cgroup'] == 'missing':
            lines.append('(memory and CPU figures are not available in this environment)')
        if self.extra['estimated_tokens']:
            lines.append('(tokens include an estimate of %s for conversation steps still running; the estimate is '
                         'low, the final count is higher)' % fmt_number(self.extra['estimated_tokens']))
        lines.append('Memory and CPU are sampled every %d s, disk about every minute.' % self.interval)
        return '\n'.join(lines) + '\n'


def fmt_number(value: float) -> str:
    return '{:,.0f}'.format(value) if abs(value) >= 100 else '{:.2f}'.format(value)


def verdict(budget: dict, used: dict) -> dict:
    items = {}
    for key, limit in budget.items():
        value = used.get(key)
        items[key] = {'budget': limit, 'used': value,
                      'ratio': round(value / limit, 3) if value is not None and limit else None,
                      'within': value is not None and value <= limit}
    over = [k for k, item in items.items() if not item['within']]
    return {'items': items, 'within_budget': not over, 'over': over}


def machine_notes(budget: dict, task: str, cpus, memory_mb, seconds: float) -> list[str]:
    """Budget lines a task's own machine makes meaningless: a line at or above what the container can use at all
    cannot be passed (the container hits its own limit first), so it does not limit the organization."""
    notes = []
    if 'memory_mb' in budget and memory_mb and budget['memory_mb'] >= float(memory_mb):
        notes.append('%s：内存预算 %s MB 不低于题目给的机器内存 %s MB，这一项超不了' % (
            task, fmt_number(budget['memory_mb']), memory_mb))
    if 'cpu_sec' in budget and cpus and budget['cpu_sec'] >= float(cpus) * seconds:
        notes.append('%s：CPU 预算 %s 秒不低于 %s 个 CPU 跑满 %d 秒，这一项超不了' % (
            task, fmt_number(budget['cpu_sec']), cpus, seconds))
    return notes


def budget_text(budget: dict, usage_tool: bool = True) -> str:
    """The budget section of a member's prompt ('' when there is no budget)."""
    if not budget:
        return ''
    lines = ['# Budget', '',
             'Your organization has a budget for this task. The environment does not stop you when you pass it, but '
             'going over any line fails the organization\'s finance check, whatever the task score.%s' % (
                 ' The `usage` tool shows usage so far.' if usage_tool else ''), '']
    lines += ['- %s: %s' % (NAMES[key], fmt_number(value)) for key, value in budget.items()]
    return '\n'.join(lines)
