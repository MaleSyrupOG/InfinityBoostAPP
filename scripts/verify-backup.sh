#!/usr/bin/env bash
# Automated backup restore verification.
# Restores latest backup into a temporary database, validates table counts,
# and notifies via Discord webhook on success/failure.
# Run monthly via cron: 0 3 1 * * /path/to/verify-backup.sh
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-/root/backups}"
DISCORD_WEBHOOK_URL="${DISCORD_WEBHOOK_URL:-}"
RESTORE_DB="restore_verify_$(date +%s)"
PG_USER="${POSTGRES_USER:-postgres}"
PG_HOST="${PG_HOST:-localhost}"

send_notification() {
    local status="$1"
    local message="$2"
    local color
    if [ "$status" = "success" ]; then
        color=3066993  # green
    else
        color=15158332  # red
    fi
    if [ -n "$DISCORD_WEBHOOK_URL" ]; then
        curl -s -H "Content-Type: application/json" \
            -d "{\"embeds\":[{\"title\":\"Backup Verify: ${status^^}\",\"description\":\"$message\",\"color\":$color,\"timestamp\":\"$(date -u +%Y-%m-%dT%H:%M:%SZ)\"}]}" \
            "$DISCORD_WEBHOOK_URL" > /dev/null 2>&1 || true
    fi
}

cleanup() {
    echo "[cleanup] Dropping temporary database $RESTORE_DB..."
    psql -U "$PG_USER" -h "$PG_HOST" -c "DROP DATABASE IF EXISTS \"$RESTORE_DB\";" 2>/dev/null || true
}
trap cleanup EXIT

# Find latest backup
LATEST_BACKUP=$(ls -t "$BACKUP_DIR"/*.gz 2>/dev/null | head -1)
if [ -z "$LATEST_BACKUP" ]; then
    send_notification "failure" "No backup files found in $BACKUP_DIR"
    echo "[FAIL] No backup files found"
    exit 1
fi

BACKUP_AGE_HOURS=$(( ($(date +%s) - $(stat -c %Y "$LATEST_BACKUP" 2>/dev/null || stat -f %m "$LATEST_BACKUP")) / 3600 ))
if [ "$BACKUP_AGE_HOURS" -gt 48 ]; then
    send_notification "failure" "Latest backup is ${BACKUP_AGE_HOURS}h old (>48h). Backup may not be running."
    echo "[WARN] Backup is ${BACKUP_AGE_HOURS}h old"
fi

echo "[info] Restoring $LATEST_BACKUP into $RESTORE_DB..."

# Create temp DB and restore
psql -U "$PG_USER" -h "$PG_HOST" -c "CREATE DATABASE \"$RESTORE_DB\";"
gunzip -c "$LATEST_BACKUP" | psql -U "$PG_USER" -h "$PG_HOST" -d "$RESTORE_DB" -q

# Validate core tables exist and have data
TABLES=("users" "orders" "services" "transactions")
ALL_OK=true
REPORT=""
for tbl in "${TABLES[@]}"; do
    COUNT=$(psql -U "$PG_USER" -h "$PG_HOST" -d "$RESTORE_DB" -t -A -c "SELECT COUNT(*) FROM $tbl;" 2>/dev/null || echo "ERROR")
    if [ "$COUNT" = "ERROR" ] || [ "$COUNT" = "0" ]; then
        ALL_OK=false
        REPORT="${REPORT}\\n- $tbl: FAIL ($COUNT)"
    else
        REPORT="${REPORT}\\n- $tbl: OK ($COUNT rows)"
    fi
done

if $ALL_OK; then
    send_notification "success" "Backup $(basename "$LATEST_BACKUP") restored and verified.${REPORT}"
    echo "[PASS] Backup verified successfully"
else
    send_notification "failure" "Backup $(basename "$LATEST_BACKUP") has issues:${REPORT}"
    echo "[FAIL] Backup verification failed"
    exit 1
fi
