#!/bin/bash
# Database Backup Script for Infinity Boost
# Run manually or add to crontab for automated backups
#
# Crontab example (daily at 3am):
#   0 3 * * * cd /root/InfinityBoostAPP && ./scripts/backup-database.sh >> /var/log/infinity-backup.log 2>&1

# Configuration
BACKUP_DIR="${BACKUP_DIR:-./backups}"
CONTAINER_NAME="${CONTAINER_NAME:-wow_pos_db}"
DB_NAME="${DB_NAME:-wow_pos}"
DB_USER="${DB_USER:-postgres}"
RETENTION_DAYS="${RETENTION_DAYS:-30}"
DISCORD_WEBHOOK_URL="${DISCORD_WEBHOOK_URL:-}"

# Create backup directory if it doesn't exist
mkdir -p "$BACKUP_DIR"

# Generate filename with timestamp
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_FILE="$BACKUP_DIR/wow_pos_backup_$TIMESTAMP.sql.gz"

echo "[$(date)] Starting database backup..."
echo "Container: $CONTAINER_NAME"
echo "Database: $DB_NAME"
echo "Output: $BACKUP_FILE"

# Create backup using pg_dump inside container, compress with gzip
docker exec "$CONTAINER_NAME" pg_dump -U "$DB_USER" "$DB_NAME" | gzip > "$BACKUP_FILE"

if [ $? -eq 0 ] && [ -s "$BACKUP_FILE" ]; then
    FILE_SIZE=$(du -h "$BACKUP_FILE" | cut -f1)
    echo "Backup completed successfully!"
    echo "File size: $FILE_SIZE"

    # Clean up old backups (older than RETENTION_DAYS)
    echo "Cleaning up backups older than $RETENTION_DAYS days..."
    DELETED=$(find "$BACKUP_DIR" -name "wow_pos_backup_*.sql.gz" -mtime +$RETENTION_DAYS -delete -print | wc -l)
    echo "Deleted $DELETED old backup(s)"

    # Count current backups
    BACKUP_COUNT=$(ls -1 "$BACKUP_DIR"/wow_pos_backup_*.sql.gz 2>/dev/null | wc -l)

    # Discord notification on success
    if [ -n "$DISCORD_WEBHOOK_URL" ]; then
        curl -s -H "Content-Type: application/json" -d "{
            \"embeds\": [{
                \"title\": \"Database Backup Successful\",
                \"color\": 5763719,
                \"fields\": [
                    {\"name\": \"File\", \"value\": \"$BACKUP_FILE\", \"inline\": false},
                    {\"name\": \"Size\", \"value\": \"$FILE_SIZE\", \"inline\": true},
                    {\"name\": \"Total Backups\", \"value\": \"$BACKUP_COUNT\", \"inline\": true},
                    {\"name\": \"Retention\", \"value\": \"$RETENTION_DAYS days\", \"inline\": true}
                ],
                \"timestamp\": \"$(date -u +%Y-%m-%dT%H:%M:%SZ)\"
            }]
        }" "$DISCORD_WEBHOOK_URL" > /dev/null
    fi

    echo ""
    echo "Current backups ($BACKUP_COUNT):"
    ls -lh "$BACKUP_DIR"/wow_pos_backup_*.sql.gz 2>/dev/null || echo "No backups found"
else
    echo "Backup FAILED!"

    # Discord notification on failure
    if [ -n "$DISCORD_WEBHOOK_URL" ]; then
        curl -s -H "Content-Type: application/json" -d "{
            \"embeds\": [{
                \"title\": \"Database Backup FAILED\",
                \"color\": 15548997,
                \"description\": \"Backup to $BACKUP_FILE failed. Check server logs.\",
                \"timestamp\": \"$(date -u +%Y-%m-%dT%H:%M:%SZ)\"
            }]
        }" "$DISCORD_WEBHOOK_URL" > /dev/null
    fi

    # Remove empty/failed backup file
    rm -f "$BACKUP_FILE"
    exit 1
fi

echo ""
echo "To restore, run:"
echo "  gunzip -c $BACKUP_FILE | docker exec -i $CONTAINER_NAME psql -U $DB_USER $DB_NAME"
