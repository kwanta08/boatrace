#!/usr/bin/env bash
# Sequential smoke runner: for each "HH:MM:SS JCD RNO", wait until that time, then run today --race once.
# One process at a time (no parallel fetching); page interval is enforced inside boatev (page lock + 3 s waits).
cd /c/Users/81901/boatrace || exit 1
L=.claude/loop/s21-paper-prep-today-smoke/logs
while read -r at jcd rno; do
  [ -z "$at" ] && continue
  target=$(date -d "$at" +%s)
  while [ "$(date +%s)" -lt "$target" ]; do sleep 5; done
  lf="$L/race-$jcd-$(printf %02d "$rno")-$(date +%H%M%S).log"
  echo "=== $(date '+%F %T') race $jcd $rno"
  PYTHONIOENCODING=utf-8 .venv/Scripts/python -m boatev today --race "$jcd" "$rno" --config config.yaml > "$lf" 2>&1
  code=$?
  cat "$lf"
  echo "exit=$code  $(date '+%T')"
done < "$1"
