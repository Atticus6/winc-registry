#!/usr/bin/env bash
set -euo pipefail

for attempt in 1 2 3; do
  if git clone --bare --single-branch --branch main https://github.com/DEEIX-AI/winc-plugins.git .cache/winc-plugins.git; then
    break
  fi
  if [[ "$attempt" == 3 ]]; then exit 1; fi
  sleep "$((attempt * 3))"
done
