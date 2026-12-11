#!/usr/bin/env bash
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 <backup-file.dump.gz> [target-db]" >&2
  exit 1
fi

BACKUP_GZ="$1"
TARGET_DB="${2:-${POSTGRES_DB:-kalasaarthi}}"
COMPOSE_FILE="${COMPOSE_FILE:-infra/docker-compose.yml}"
POSTGRES_USER="${POSTGRES_USER:-kalasaarthi}"

if [ ! -f "${BACKUP_GZ}" ]; then
  echo "Backup file not found: ${BACKUP_GZ}" >&2
  exit 1
fi

gunzip -c "${BACKUP_GZ}" | docker compose -f "${COMPOSE_FILE}" exec -T postgres \
  pg_restore -U "${POSTGRES_USER}" -d "${TARGET_DB}" --clean --if-exists --no-owner --no-acl

echo "Restore completed into database: ${TARGET_DB}"
