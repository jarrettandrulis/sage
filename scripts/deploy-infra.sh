#!/bin/bash
# Deploy Sage infrastructure (postgres, server, store) to a remote node.
#
# Usage: ./scripts/deploy-infra.sh <hostname> [user]
#
# This script:
# 1. Builds server/store container images locally
# 2. Ships images + deployment manifest to the node
# 3. Loads images via podman on the node
# 4. Creates storage directories
# 5. Installs deployment manifest
# 6. Installs/upgrades sagent via the server's install endpoint
#
# After this, sagent on the node bootstraps: postgres → server → store

set -e

HOST="${1:?Usage: $0 <hostname> <user> [deployment-yaml]}"
USER="${2:?Usage: $0 <hostname> <user> [deployment-yaml]}"
DEPLOYMENT_YAML="${3:-deployments/${HOST}.yaml}"
SSH="ssh ${USER}@${HOST}"
SCP="scp"

if [ ! -f "$DEPLOYMENT_YAML" ]; then
    echo "Error: deployment manifest not found: $DEPLOYMENT_YAML"
    echo "Pass it as the third arg or create deployments/${HOST}.yaml."
    echo "See deployments/example.yaml for the template."
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

echo "=========================================="
echo "Deploying Sage Infrastructure to ${HOST}"
echo "=========================================="

# 1. Build container images
echo ""
echo "Step 1: Building container images..."
cd "$PROJECT_DIR"
podman build -t sage_server:latest -f sage_server/Dockerfile .
podman build -t sage_store:latest -f sage_store/Dockerfile .

# 2. Export and copy to remote
echo ""
echo "Step 2: Exporting and copying images..."
TMPDIR=$(mktemp -d)
trap 'rm -rf "$TMPDIR"' EXIT
podman save sage_server:latest | gzip -c > "$TMPDIR/sage_server.tar.gz"
podman save sage_store:latest | gzip -c > "$TMPDIR/sage_store.tar.gz"
echo "  sage_server.tar.gz: $(du -h "$TMPDIR/sage_server.tar.gz" | cut -f1)"
echo "  sage_store.tar.gz:  $(du -h "$TMPDIR/sage_store.tar.gz" | cut -f1)"
$SCP "$TMPDIR/sage_server.tar.gz" "$TMPDIR/sage_store.tar.gz" "${USER}@${HOST}:/tmp/"
$SCP "$DEPLOYMENT_YAML" "${USER}@${HOST}:/tmp/deployments.yaml"

# 3. Load images on remote
echo ""
echo "Step 3: Loading images on ${HOST}..."
# Load images as root (sagent runs as root, rootless podman has separate image stores)
$SSH -t "sudo podman load -i /tmp/sage_server.tar.gz && sudo podman load -i /tmp/sage_store.tar.gz && rm -f /tmp/sage_server.tar.gz /tmp/sage_store.tar.gz"

# 4. Create storage directories
echo ""
echo "Step 4: Creating storage directories..."
# Create dirs: postgres data needs UID 70 (alpine postgres user), rest owned by root
$SSH -t "sudo mkdir -p /mnt/v0/sage/artifacts /mnt/v1/sage/postgres /mnt/v1/sage/logs /mnt/v1/sage/packages && sudo chown -R 70:70 /mnt/v1/sage/postgres"

# 5. Install deployment manifest
echo ""
echo "Step 5: Installing deployment manifest..."
$SSH -t "sudo mkdir -p /etc/sage && sudo cp /tmp/deployments.yaml /etc/sage/deployments.yaml"

# 6. Install/upgrade sagent via server install endpoint
echo ""
echo "Step 6: Installing sagent..."
LOCAL_IP=$(python3 -c 'import socket; s=socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(("8.8.8.8", 80)); print(s.getsockname()[0]); s.close()')
echo "  Installing from http://${LOCAL_IP}:54321/install..."
$SSH -t "curl -s http://${LOCAL_IP}:54321/install | sudo bash"

echo ""
echo "=========================================="
echo "Deployment complete!"
echo ""
echo "Sagent on ${HOST} will now bootstrap:"
echo "  1. postgres    (port 5432)"
echo "  2. sage-server (port 54321)"
echo "  3. sage-store  (port 54322)"
echo ""
echo "Monitor: ssh ${USER}@${HOST} 'sudo journalctl -u sagent -f'"
echo "=========================================="
