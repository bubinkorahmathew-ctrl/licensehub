#!/usr/bin/env bash
# Deploys the newest commit on main once its CI run has passed. Run by licensehub-deploy.timer.
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/licensehub-v2}"
STATE_DIR="${STATE_DIR:-/var/lib/licensehub-deploy}"
DEPLOY="${DEPLOY:-/usr/local/sbin/licensehub-deploy}"
RUNS_URL="https://api.github.com/repos/bubinkorahmathew-ctrl/licensehub/actions/workflows/ci.yml/runs"
export GIT_TERMINAL_PROMPT=0

cd "$APP_DIR"
commit="$(git ls-remote origin refs/heads/main | cut -f1)"
[[ "$commit" =~ ^[0-9a-f]{40}$ ]] || { echo "Could not read main from GitHub" >&2; exit 1; }
[[ "$commit" != "$(git rev-parse HEAD)" ]] || exit 0
# A commit that failed to deploy is not retried until this file is removed.
[[ "$commit" != "$(cat "$STATE_DIR/failed" 2>/dev/null || true)" ]] || exit 0

result="$(curl -fsS -m 20 "$RUNS_URL?head_sha=$commit&branch=main&event=push&per_page=1" | python3 -c '
import json, sys
runs = json.load(sys.stdin)["workflow_runs"]
ok = runs and runs[0]["head_sha"] == sys.argv[1] and runs[0]["status"] == "completed"
print(runs[0]["conclusion"] if ok else "pending")' "$commit")"
if [[ "$result" != success ]]; then
  echo "Not deploying $commit: CI is $result"
  exit 0
fi

echo "CI passed; deploying $commit"
if ! "$DEPLOY" "$commit"; then
  mkdir -p "$STATE_DIR"
  echo "$commit" > "$STATE_DIR/failed"
  exit 1
fi
