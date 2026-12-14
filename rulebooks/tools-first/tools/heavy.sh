#!/bin/sh
# Queue a build or test run so that at most one runs at a time in the team:
#     sh /orgbench/tools/heavy.sh <command> [args...]
# Waits for the team lock, logs the run in /orgbench/team/running.md, runs the command, frees the lock.
# A lock older than 30 minutes is treated as left over and taken.
lock=/orgbench/team/.heavy.lock
who=${ORGBENCH_MEMBER:-member}
if [ $# -eq 0 ]; then
  echo "usage: sh /orgbench/tools/heavy.sh <command> [args...]" >&2
  exit 2
fi
waited=0
while ! mkdir "$lock" 2>/dev/null; do
  if [ -n "$(find "$lock" -maxdepth 0 -mmin +30 2>/dev/null)" ]; then
    rmdir "$lock" 2>/dev/null
    continue
  fi
  if [ $((waited % 30)) -eq 0 ]; then
    echo "heavy.sh: waiting for the team lock ($(cat /orgbench/team/.heavy.owner 2>/dev/null))" >&2
  fi
  sleep 2
  waited=$((waited + 2))
done
echo "$who: $*" > /orgbench/team/.heavy.owner
trap 'rm -f /orgbench/team/.heavy.owner; rmdir "$lock" 2>/dev/null' EXIT INT TERM
echo "$(date -u +%H:%M:%S) start $who (waited ${waited}s): $*" >> /orgbench/team/running.md
"$@"
status=$?
echo "$(date -u +%H:%M:%S) end $who, exit $status" >> /orgbench/team/running.md
exit $status
