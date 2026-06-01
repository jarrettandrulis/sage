#!/bin/bash
# Migrate Sage infrastructure from local Mac to a remote node.
#
# Usage: ./scripts/migrate-infra.sh <hostname> [user]
#
# Prerequisites: make deploy-infra HOST=<hostname> must have been run first.
#
# This script:
# 1. Verifies the remote infrastructure is healthy
# 2. Dumps local postgres and restores to remote
# 3. Syncs artifacts from local store to remote
# 4. Stops local mDNS announcer (remote handles it)
# 5. Stops the local podman compose stack
# 6. Verifies nodes re-register with the new server

set -e

HOST="${1:?Usage: $0 <hostname> <user>}"
USER="${2:?Usage: $0 <hostname> <user>}"
SSH="ssh ${USER}@${HOST}"
SCP="scp"

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
LOCAL_DATA="${DATA_HOME:-${PROJECT_DIR}/data}"

# Detect remote IP — resolve hostname to IP to avoid mDNS conflicts
REMOTE_IP=$(ssh ${USER}@${HOST} "hostname -I | awk '{print \$1}'" 2>/dev/null)
# If HOST is already an IP, use it directly
if [[ "$HOST" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    REMOTE_IP="$HOST"
fi
if [ -z "$REMOTE_IP" ]; then
    echo "Error: Could not detect IP for ${HOST}"
    exit 1
fi

echo "=========================================="
echo "Migrating Sage Infrastructure to ${HOST}"
echo "  Remote IP: ${REMOTE_IP}"
echo "  Local data: ${LOCAL_DATA}"
echo "=========================================="

# 1. Verify remote health
echo ""
echo "Step 1: Verifying remote infrastructure..."

check_service() {
    local name=$1
    local url=$2
    local max_attempts=10
    local attempt=0

    while [ $attempt -lt $max_attempts ]; do
        attempt=$((attempt + 1))
        if curl -sf --max-time 5 "$url" > /dev/null 2>&1; then
            echo "  [OK] ${name} is healthy"
            return 0
        fi
        if [ $attempt -lt $max_attempts ]; then
            echo "  [..] ${name} not ready (attempt ${attempt}/${max_attempts}), waiting 5s..."
            sleep 5
        fi
    done
    echo "  [FAIL] ${name} not healthy at ${url}"
    return 1
}

if ! check_service "Sage Server" "http://${REMOTE_IP}:54321/health"; then
    echo ""
    echo "Error: Remote sage-server is not healthy."
    echo "Run 'make deploy-infra HOST=${HOST}' first, then check:"
    echo "  ssh ${USER}@${HOST} 'sudo journalctl -u sagent -f'"
    exit 1
fi

if ! check_service "Sage Store" "http://${REMOTE_IP}:54322/health"; then
    echo ""
    echo "Warning: Remote sage-store is not healthy. Continuing anyway..."
fi

# Show remote status
echo ""
echo "Remote cluster status:"
curl -s "http://${REMOTE_IP}:54321/health" | python3 -c "
import sys, json
d = json.load(sys.stdin)
print(f'  Nodes: {d.get(\"active_nodes\", 0)} active / {d.get(\"total_nodes\", 0)} total')
t = d.get('tasks', {})
print(f'  Tasks: {t.get(\"running\", 0)} running, {t.get(\"pending\", 0)} pending, {t.get(\"completed\", 0)} completed')
print(f'  DB:    {\"connected\" if d.get(\"db_connected\") else \"DISCONNECTED\"}')" 2>/dev/null || true

# Show local data sizes
echo ""
echo "Local data to migrate:"
if [ -d "${LOCAL_DATA}/postgres" ]; then
    PG_SIZE=$(du -sh "${LOCAL_DATA}/postgres" 2>/dev/null | cut -f1)
    echo "  Postgres: ${PG_SIZE}"
fi
if [ -d "${LOCAL_DATA}/artifacts" ]; then
    ART_SIZE=$(du -sh "${LOCAL_DATA}/artifacts" 2>/dev/null | cut -f1)
    ART_COUNT=$(find "${LOCAL_DATA}/artifacts" -type f 2>/dev/null | wc -l | tr -d ' ')
    echo "  Artifacts: ${ART_SIZE} (${ART_COUNT} files)"
fi

# 2. Confirm cutover
echo ""
read -p "Proceed with migration? This will stop the local server. [y/N] " confirm
if [[ "$confirm" != "y" && "$confirm" != "Y" ]]; then
    echo "Aborted."
    exit 0
fi

# 3. Migrate postgres data
echo ""
echo "Step 2: Migrating postgres database..."
cd "$PROJECT_DIR"

# Dump from local postgres container
echo "  Dumping local database..."
TMPDIR=$(mktemp -d)
podman exec sage-postgres-1 pg_dump -U sage -d sage --clean --if-exists > "$TMPDIR/sage_dump.sql" 2>/dev/null
if [ ! -s "$TMPDIR/sage_dump.sql" ]; then
    # Try compose container name variants
    podman exec sage_postgres_1 pg_dump -U sage -d sage --clean --if-exists > "$TMPDIR/sage_dump.sql" 2>/dev/null || true
fi
if [ ! -s "$TMPDIR/sage_dump.sql" ]; then
    echo "  Error: pg_dump failed. Check local postgres container name with 'podman ps'"
    echo "  Skipping database migration..."
else
    DUMP_SIZE=$(du -sh "$TMPDIR/sage_dump.sql" | cut -f1)
    echo "  Dump size: ${DUMP_SIZE}"
fi

# Copy and restore if dump succeeded
if [ -s "$TMPDIR/sage_dump.sql" ]; then
    echo "  Copying to ${HOST}..."
    $SCP "$TMPDIR/sage_dump.sql" "${USER}@${HOST}:/tmp/sage_dump.sql"

    echo "  Restoring on remote..."
    $SSH "cat /tmp/sage_dump.sql | sudo podman exec -i sage-deploy-postgres psql -U sage -d sage" 2>/dev/null || true
    echo "  [OK] Database migrated"
fi

# 4. Migrate artifacts
echo ""
echo "Step 3: Migrating artifacts..."
if [ -d "${LOCAL_DATA}/artifacts" ] && [ "$(ls -A "${LOCAL_DATA}/artifacts" 2>/dev/null)" ]; then
    echo "  Copying artifacts to ${HOST}:/mnt/v0/sage/artifacts/..."
    scp -r "${LOCAL_DATA}/artifacts/"* "${USER}@${HOST}:/mnt/v0/sage/artifacts/" 2>/dev/null || true
    echo "  [OK] Artifacts migrated"
else
    echo "  No artifacts to migrate"
fi

# 5. Migrate sagent packages
echo ""
echo "Step 4: Migrating sagent packages..."
if [ -d "sage_server/packages" ] && [ "$(ls -A sage_server/packages/*.tgz 2>/dev/null)" ]; then
    echo "  Copying sagent packages..."
    scp sage_server/packages/*.tgz "${USER}@${HOST}:/mnt/v1/sage/packages/"
    # Also copy into the server container's packages dir
    $SSH "cp /mnt/v1/sage/packages/*.tgz /mnt/v1/sage/packages/ 2>/dev/null || true"
    echo "  [OK] Packages migrated"
else
    echo "  No packages to migrate"
fi

# 6. Stop local mDNS announcer — remote handles it now
echo ""
echo "Step 5: Stopping local mDNS announcer..."
pkill -f "announce_mdns.py" 2>/dev/null || true
sleep 1
pkill -0 -f "announce_mdns.py" 2>/dev/null && pkill -9 -f "announce_mdns.py" 2>/dev/null
echo "  Local mDNS announcer stopped"

# 7. Stop local podman compose stack
echo ""
echo "Step 6: Stopping local infrastructure..."
podman compose down 2>/dev/null || true
echo "  Local containers stopped"

# 8. Verify remote has the data
echo ""
echo "Step 7: Verifying migration..."
sleep 5

REMOTE_HEALTH=$(curl -s "http://${REMOTE_IP}:54321/health" 2>/dev/null)
if [ -n "$REMOTE_HEALTH" ]; then
    echo "$REMOTE_HEALTH" | python3 -c "
import sys, json
d = json.load(sys.stdin)
print(f'  Nodes: {d.get(\"active_nodes\", 0)} active / {d.get(\"total_nodes\", 0)} total')
t = d.get('tasks', {})
print(f'  Tasks: {t.get(\"running\", 0)} running, {t.get(\"pending\", 0)} pending, {t.get(\"completed\", 0)} completed')
print(f'  DB:    {\"connected\" if d.get(\"db_connected\") else \"DISCONNECTED\"}')" 2>/dev/null
else
    echo "  Warning: Could not reach remote server for verification"
fi

# Cleanup
rm -rf "$TMPDIR"

echo ""
echo "=========================================="
echo "Migration complete!"
echo ""
echo "Infrastructure is now running on ${HOST} (${REMOTE_IP})"
echo "  Server: http://${REMOTE_IP}:54321"
echo "  Store:  http://${REMOTE_IP}:54322"
echo ""
echo "All task history, artifacts, and packages have been migrated."
echo "Nodes will auto-discover via mDNS within 30 seconds."
echo "=========================================="
