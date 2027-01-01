#!/usr/bin/env bash
# Isolated PostgreSQL 17 backup script for Sparkwings License Hub 2.0 (NEVER touches /opt/licensehub)
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/licensehub-v2}"
BACKUP_DIR="${BACKUP_DIR:-/opt/licensehub-v2/backups}"
RETENTION_DAYS="${RETENTION_DAYS:-30}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${BACKUP_DIR}/licensehub_v2_${TIMESTAMP}.sql.gz"

mkdir -p "${BACKUP_DIR}"
chmod 700 "${BACKUP_DIR}"

cd "${APP_DIR}"
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --clean --if-exists' \
  | gzip -9 > "${OUT_FILE}"

chmod 600 "${OUT_FILE}"
sha256sum "${OUT_FILE}" > "${OUT_FILE}.sha256"

# Prune old backups beyond RETENTION_DAYS
find "${BACKUP_DIR}" -name "licensehub_v2_*.sql.gz*" -type f -mtime "+${RETENTION_DAYS}" -delete

echo "Backup completed: ${OUT_FILE}"
