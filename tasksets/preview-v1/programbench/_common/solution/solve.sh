#!/usr/bin/env bash
# Admission check only, see scripts/port_programbench.py.
set -euo pipefail
cd /workspace
printf '#!/bin/sh\ncp /opt/orgbench-reference-executable ./executable\n' > compile.sh
chmod +x compile.sh
