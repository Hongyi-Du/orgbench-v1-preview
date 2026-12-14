#!/bin/bash
cat > /app/stats.py <<'EOF'
"""Small statistics helpers."""
from collections import Counter


def mean(values):
    return sum(values) / len(values)


def median(values):
    ordered = sorted(values)
    n = len(ordered)
    middle = n // 2
    return float(ordered[middle]) if n % 2 else (ordered[middle - 1] + ordered[middle]) / 2


def mode(values):
    counts = Counter(values)
    best = max(counts.values())
    return min(v for v, c in counts.items() if c == best)


def zscores(values):
    m = mean(values)
    sd = (sum((v - m) ** 2 for v in values) / len(values)) ** 0.5
    return [0.0 if sd == 0 else (v - m) / sd for v in values]
EOF
