#!/usr/bin/env bash
# The answer: the community's own proof files (and helper modules only they import), put back in place.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
tar -xzf "$here/answer.tar.gz" -C /workspace
