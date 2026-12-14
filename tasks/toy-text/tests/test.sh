#!/bin/bash
# Grades /app/textkit.py phase by phase and writes /logs/verifier/reward.json (numbers only).
mkdir -p /logs/verifier
python3 /tests/check.py
