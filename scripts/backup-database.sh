#!/bin/bash
# Database Backup Script for Infinity Boost
# Run manually or add to crontab for automated backups

# Configuration
BACKUP_DIR="${BACKUP_DIR:-./backups}"
CONTAINER_NAME="${CONTAINER_NAME:-wow_pos_db}"
DB_NAME="${DB_NAME:-wow_pos}"
DB_USER="${DB_USER:-postgres}"
RETENTION_DAYS="${RETENTION_DAYS:-7}"

# Create backup directory if it doesn't exist
mkdir -p "$BACKUP_DIR"

# Generate filename with timestamp
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_FILE="$BACKUP_DIR/wow_pos_backup_$TIMESTAMP.sql.gz"

echo "Starting database backup..."
echo "Container: $CONTAINER_NAME"
echo "Database: $DB_NAME"
echo "Output: $BACKUP_FILE"

# Create backup using pg_dump inside container, compress with gzip
docker exec "$CONTAINER_NAME" pg_dump -U "$DB_USER" "$DB_NAME" | gzip > "$BACKUP_FILE"

if [ $? -eq 0 ]; then
    echo "Backup completed successfully!"
    echo "File size: $(du -h "$BACKUP_FILE" | cut -f1)"

    # Clean up old backups (older than RETENTION_DAYS)
    echo "Cleaning up backups older than $RETENTION_DAYS days..."
    find "$BACKUP_DIR" -name "wow_pos_backup_*.sql.gz" -mtime +$RETENTION_DAYS -delete

    # List current backups
    echo ""
    echo "Current backups:"
    ls -lh "$BACKUP_DIR"/wow_pos_backup_*.sql.gz 2>/dev/null || echo "No backups found"
else
    echo "Backup FAILED!"
    exit 1
fi

echo ""
echo "To restore, run:"
echo "  gunzip -c $BACKUP_FILE | docker exec -i $CONTAINER_NAME psql -U $DB_USER $DB_NAME"
