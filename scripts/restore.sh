#!/bin/bash
# ──────────────────────────────────────────────
# Restore script: validates checksum then restores from .sql dump.
# Usage: ./scripts/restore.sh <backup_file.sql>
# ──────────────────────────────────────────────
set -euo pipefail

BACKUP_FILE="${1:?Usage: ./scripts/restore.sh <backup_file.sql>}"

if [ ! -f "${BACKUP_FILE}" ]; then
    echo "ERROR: Backup file not found: ${BACKUP_FILE}"
    exit 1
fi

# Verify checksum if available
CHECKSUM_FILE="${BACKUP_FILE}.sha256"
if [ -f "${CHECKSUM_FILE}" ]; then
    echo "Verifying checksum..."
    if sha256sum -c "${CHECKSUM_FILE}"; then
        echo "Checksum OK."
    else
        echo "ERROR: Checksum mismatch! Backup may be corrupted."
        exit 1
    fi
else
    echo "WARNING: No checksum file found. Proceeding without verification."
fi

echo "Restoring database from: ${BACKUP_FILE}"
docker exec -i $(docker compose ps -q db) psql -U postgres budget_db < "${BACKUP_FILE}"
echo "Restore complete."
