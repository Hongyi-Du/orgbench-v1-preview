"""Token usage of OrgAgent members with the route's phantom cache reads taken out (no model, offline).

On 2026-11-27 the user-settings route reported 0.4-1.1 M cache-read tokens on requests whose real size was about
40-85 K (docs/modes.md, --member-compact). The CLI's cost figures follow those counts, so a run's reported list-price
estimate depends on when it ran. This reads each member's stream.jsonl and rebuilds the cache reads per API call:

- a call's cache read can be at most the previous call's prompt in the same session (input + cache creation + cache
  read of that call, after this correction); the first call of a session at most FIRST_CAP tokens (the CLI's own
  system prompt and tools, which another session may have cached); after a compaction the prompt is the compacted
  size the CLI reports (compact_boundary post_tokens). A resumed launch continues its session's prompt.
- one API call is one message id (the CLI prints one assistant event per content block, all with the same usage).

Calls in normal periods change by under 1 % (a call's own output is not counted in the next prompt); phantom calls
drop to their session's real growth. The list-price estimate is then rebuilt from the CLI's own per-model figures:
prices are fitted to the sessions' result events (modelUsage tokens against costUSD), so no price table is assumed.

Usage: python scripts/usage_corrected.py RUN_DIR [--json OUT]
Prints per trial and member: calls, reported and corrected cache reads, phantom share, reported and corrected cost.
"""
import argparse
import json
import sys
from pathlib import Path

FIRST_CAP = 50_000
FIELDS = ('input_tokens', 'output_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens')
MODEL_FIELDS = ('inputTokens', 'outputTokens', 'cacheReadInputTokens', 'cacheCreationInputTokens')


def read_stream(path: Path):
    """(calls, results): calls = [{session, id, usage}] in order, one per API message; results = result events."""
    calls, results, seen, session = [], [], set(), None
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get('type')
        if kind == 'system' and event.get('subtype') == 'init':
            session = event.get('session_id') or session
        elif kind == 'system' and event.get('subtype') == 'compact_boundary':
            post = (event.get('compact_metadata') or {}).get('post_tokens')
            calls.append({'session': session, 'compacted_to': post})
        elif kind == 'assistant' and isinstance(event.get('message'), dict):
            message = event['message']
            key = (session, message.get('id'))
            if message.get('id') and key in seen:
                continue
            seen.add(key)
            if str(message.get('model') or '').startswith('<'):
                continue      # the CLI's own synthetic messages make no API call
            usage = message.get('usage') or {}
            calls.append({'session': session, 'id': message.get('id'),
                          'usage': {f: int(usage.get(f) or 0) for f in FIELDS}})
        elif kind == 'result':
            results.append(event)
    return calls, results


def correct(calls):
    """Corrected cache reads per call (same order); returns (reported_cr, corrected_cr, rows)."""
    prompt: dict = {}
    reported = corrected = 0
    rows = []
    for call in calls:
        if 'compacted_to' in call:
            if call['compacted_to'] is not None:
                prompt[call['session']] = int(call['compacted_to'])
            continue
        usage = call['usage']
        read = usage['cache_read_input_tokens']
        cap = prompt.get(call['session'], FIRST_CAP)
        fixed = min(read, cap)
        prompt[call['session']] = usage['input_tokens'] + usage['cache_creation_input_tokens'] + fixed
        reported += read
        corrected += fixed
        rows.append({'id': call['id'], 'reported_cache_read': read, 'corrected_cache_read': fixed,
                     'prompt': prompt[call['session']]})
    return reported, corrected, rows


def fit_prices(results):
    """Per-token list prices (input, output, cache read, cache write) fitted to result events: least squares of
    costUSD on the four token counts, one row per session's last result (the CLI's figures are cumulative)."""
    last = {}
    for event in results:
        for model, figures in (event.get('modelUsage') or {}).items():
            last[(event.get('session_id'), model)] = figures
    rows = [([float(f.get(k) or 0) for k in MODEL_FIELDS], float(f.get('costUSD') or 0)) for f in last.values()]
    rows = [r for r in rows if r[1] > 0]
    if len(rows) < 4:
        return None
    # normal equations, 4 x 4, solved by Gaussian elimination (no numpy in the CLI's Python)
    a = [[sum(x[i] * x[j] for x, _ in rows) for j in range(4)] for i in range(4)]
    b = [sum(x[i] * y for x, y in rows) for i in range(4)]
    for col in range(4):
        pivot = max(range(col, 4), key=lambda r: abs(a[r][col]))
        if abs(a[pivot][col]) < 1e-12:
            return None
        a[col], a[pivot], b[col], b[pivot] = a[pivot], a[col], b[pivot], b[col]
        for r in range(4):
            if r != col:
                factor = a[r][col] / a[col][col]
                a[r] = [v - factor * w for v, w in zip(a[r], a[col])]
                b[r] -= factor * b[col]
    return [b[i] / a[i][i] for i in range(4)]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('run_dir')
    parser.add_argument('--json')
    args = parser.parse_args(argv)
    run_dir = Path(args.run_dir)
    streams = sorted(run_dir.glob('**/agent/members/*/stream.jsonl'))
    per_stream, all_results = [], []
    for stream in streams:
        calls, results = read_stream(stream)
        all_results += results
        reported, corrected, _ = correct(calls)
        last = {}
        for event in results:
            last[event.get('session_id')] = event
        cost = sum(float(e.get('total_cost_usd') or 0) for e in last.values())
        per_stream.append({'stream': stream.as_posix(), 'trial': stream.parents[3].name, 'member': stream.parent.name,
                           'calls': sum(1 for c in calls if 'usage' in c),
                           'reported_cache_read': reported, 'corrected_cache_read': corrected,
                           'phantom_cache_read': reported - corrected, 'reported_cost_usd': round(cost, 4)})
    prices = fit_prices(all_results)
    for row in per_stream:
        if prices:
            row['corrected_cost_usd'] = round(row['reported_cost_usd'] - row['phantom_cache_read'] * prices[2], 4)
    summary = {'run_dir': run_dir.as_posix(), 'first_cap': FIRST_CAP,
               'fitted_prices_per_mtok': prices and [round(p * 1e6, 4) for p in prices], 'members': per_stream}
    print('fitted list prices per M tokens (input, output, cache read, cache write): %s'
          % summary['fitted_prices_per_mtok'])
    for row in per_stream:
        share = row['phantom_cache_read'] / row['reported_cache_read'] if row['reported_cache_read'] else 0
        print('%s %s: %d calls, cache read %d -> %d (phantom %.0f%%), cost %.2f -> %s'
              % (row['trial'], row['member'], row['calls'], row['reported_cache_read'], row['corrected_cache_read'],
                 100 * share, row['reported_cost_usd'], row.get('corrected_cost_usd')))
    if args.json:
        Path(args.json).write_text(json.dumps(summary, indent=1), encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main())
