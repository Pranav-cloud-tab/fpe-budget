#!/bin/bash
# ──────────────────────────────────────────────
# Backup script: dumps PostgreSQL and stores with checksum.
# Usage: ./scripts/backup.sh [output_dir]
# ──────────────────────────────────────────────
set -euo pipefail

OUTPUT_DIR="${1:-./backups}"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="${OUTPUT_DIR}/budget_db_${TIMESTAMP}.sql"

mkdir -p "${OUTPUT_DIR}"

echo "Starting backup..."
docker exec $(docker compose ps -q db) pg_dump -U postgres budget_db > "${BACKUP_FILE}"

# Generate checksum for integrity verification
sha256sum "${BACKUP_FILE}" > "${BACKUP_FILE}.sha256"

echo "Backup created: ${BACKUP_FILE}"
echo "Checksum:       ${BACKUP_FILE}.sha256"

# Keep only last 10 backups (rotation)
ls -t "${OUTPUT_DIR}"/budget_db_*.sql | tail -n +11 | xargs -r rm --
ls -t "${OUTPUT_DIR}"/budget_db_*.sql.sha256 | tail -n +11 | xargs -r rm --

echo "Backup complete."
