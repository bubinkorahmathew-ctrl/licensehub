#!/usr/bin/env bash
# Deploys one commit of origin/main to /opt/licensehub-v2, and rolls back if it is not healthy.
# Installed as /usr/local/sbin/licensehub-deploy and run by GitHub Actions over SSH with a key that
# authorized_keys restricts to this command. The commit is the only input it accepts.
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/licensehub-v2}"
export BACKUP_DIR="${BACKUP_DIR:-/var/backups/licensehub-v2}"
SERVICES=(web celery-worker celery-beat)
COMMIT="${SSH_ORIGINAL_COMMAND:-${1:-}}"

fail() { echo "ERROR: $*" >&2; exit 1; }

[[ "$COMMIT" =~ ^[0-9a-f]{40}$ ]] || fail "expected a full commit SHA"
exec 9>/run/lock/licensehub-deploy.lock
flock -w 600 9 || fail "another deployment is still running"

cd "$APP_DIR"
[[ -z "$(git status --porcelain --untracked-files=no)" ]] || fail "$APP_DIR has uncommitted changes"
git fetch --quiet origin main
git merge-base --is-ancestor "$COMMIT" origin/main || fail "$COMMIT is not on origin/main"
PREVIOUS="$(git rev-parse HEAD)"

healthy() {
  for _ in $(seq 30); do
    curl -fsS -m 3 http://127.0.0.1:8801/health/ready/ >/dev/null 2>&1 && return 0
    sleep 2
  done
  return 1
}

rollback() {
  trap - ERR
  echo "Deployment failed; returning to $PREVIOUS" >&2
  git checkout --quiet --detach "$PREVIOUS"
  for s in "${SERVICES[@]}"; do docker tag "licensehub-v2-$s:previous" "licensehub-v2-$s:latest"; done
  docker compose up -d --no-build "${SERVICES[@]}"
  healthy && echo "The previous version is running again." >&2 || echo "The previous version is NOT healthy." >&2
  echo "Migrations are not reversed. Database backup: $BACKUP_DIR" >&2
  exit 1
}

bash deploy/scripts/backup_db.sh
for s in "${SERVICES[@]}"; do docker tag "licensehub-v2-$s:latest" "licensehub-v2-$s:previous"; done

trap rollback ERR
git checkout --quiet --detach "$COMMIT"
docker compose build --quiet "${SERVICES[@]}"
docker compose run --rm --no-deps -T web python manage.py migrate --noinput </dev/null
docker compose run --rm --no-deps -T web python manage.py collectstatic --noinput </dev/null
docker compose up -d --no-build "${SERVICES[@]}"
healthy
trap - ERR

docker image prune --force --filter "label=com.docker.compose.project=licensehub-v2" >/dev/null
echo "Deployed $COMMIT"
