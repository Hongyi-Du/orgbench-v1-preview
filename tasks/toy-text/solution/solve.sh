#!/bin/bash
cat > /app/textkit.py <<'EOF'
"""Small text helpers."""
import re
from collections import Counter

WORD = re.compile(r"[A-Za-z0-9']+")


def _words(text):
    return WORD.findall(text)


def word_count(text):
    return len(_words(text))


def top_words(text, n):
    counts = Counter(w.lower() for w in _words(text))
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:n]


def reverse_words(text):
    return ' '.join(reversed(_words(text)))


def is_pangram(text):
    return set('abcdefghijklmnopqrstuvwxyz') <= set(text.lower())
EOF
