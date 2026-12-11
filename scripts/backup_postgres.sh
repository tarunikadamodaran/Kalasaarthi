#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-./backups}"
COMPOSE_FILE="${COMPOSE_FILE:-infra/docker-compose.yml}"
POSTGRES_USER="${POSTGRES_USER:-kalasaarthi}"
POSTGRES_DB="${POSTGRES_DB:-kalasaarthi}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"

mkdir -p "${BACKUP_DIR}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${BACKUP_DIR}/kalasaarthi_${TIMESTAMP}.dump"

docker compose -f "${COMPOSE_FILE}" exec -T postgres \
  pg_dump -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" -Fc --no-owner --no-acl \
  > "${OUT_FILE}"

gzip -f "${OUT_FILE}"
find "${BACKUP_DIR}" -name "kalasaarthi_*.dump.gz" -mtime +"${RETENTION_DAYS}" -delete
echo "Backup created: ${OUT_FILE}.gz"
