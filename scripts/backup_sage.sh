#!/bin/bash
# scripts/backup_sage.sh
# Backup script for Sage data (PostgreSQL + artifacts).

set -e

DATA_HOME="$HOME/Library/Application Support/Sage"
BACKUP_ROOT="$HOME/SageBackups"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_DIR="$BACKUP_ROOT/sage_backup_$TIMESTAMP"

echo "Sage Backup Utility"
echo "==================="
echo "Source: $DATA_HOME"
echo "Dest:   $BACKUP_DIR"

if [ ! -d "$DATA_HOME" ]; then
    echo "Error: Data directory not found at $DATA_HOME"
    exit 1
fi

mkdir -p "$BACKUP_DIR"

# 1. Backup PostgreSQL database
echo "Backing up PostgreSQL database..."
DB_USER="${SAGE_DB_USER:-sage}"
DB_NAME="${SAGE_DB_NAME:-sage}"
DB_PORT="${SAGE_DB_PORT:-5432}"

if command -v pg_dump &> /dev/null; then
    pg_dump -U "$DB_USER" -p "$DB_PORT" "$DB_NAME" > "$BACKUP_DIR/sage_database.sql" 2>/dev/null || {
        echo "Warning: pg_dump failed. Is PostgreSQL running?"
    }
else
    echo "Warning: pg_dump not found. PostgreSQL backup skipped."
fi

# 2. Copy artifacts directory
echo "Copying artifacts..."
if [ -d "$DATA_HOME/artifacts" ]; then
    rsync -av --exclude 'logs/' "$DATA_HOME/artifacts/" "$BACKUP_DIR/artifacts/"
fi

echo "Compressing..."
cd "$BACKUP_ROOT"
tar -czf "sage_backup_$TIMESTAMP.tar.gz" "sage_backup_$TIMESTAMP"
rm -rf "sage_backup_$TIMESTAMP"

echo "✅ Backup complete: $BACKUP_ROOT/sage_backup_$TIMESTAMP.tar.gz"

# Optional: Cleanup old backups (keep last 5)
cd "$BACKUP_ROOT"
ls -t sage_backup_*.tar.gz | tail -n +6 | xargs rm -f 2>/dev/null || true
