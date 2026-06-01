#!/bin/bash
# Deploy llm-base:latest to a remote Sage node without reinstalling sagent.
#
# Usage: ./scripts/deploy-llm-base.sh <hostname> [user]
#
# This script:
# 1. SSH's to the node
# 2. Copies the appropriate Dockerfile.llm-base.{rocm,cuda} based on detected GPU
# 3. Runs `sudo podman build -t llm-base:latest` on the node
#
# The llm-base image provides llama-cpp-python pre-compiled with GPU support,
# so LLM inference tasks can start instantly instead of rebuilding it each time.

set -e

HOST="${1:?Usage: $0 <hostname> <user>}"
USER="${2:?Usage: $0 <hostname> <user>}"
SSH="ssh ${USER}@${HOST}"
SCP="scp"

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
SAGENT_DIR="$PROJECT_DIR/sagent"

echo "=========================================="
echo "Deploying llm-base:latest to ${HOST}"
echo "=========================================="

# 1. Detect GPU vendor on remote
echo ""
echo "Step 1: Detecting GPU vendor on ${HOST}..."
GPU_VENDOR=$($SSH "lspci 2>/dev/null | grep -iE 'VGA|Display|3D' | grep -iq nvidia && echo nvidia || (lspci 2>/dev/null | grep -iE 'VGA|Display|3D' | grep -iE 'AMD|ATI|Radeon' >/dev/null && echo amd || echo none)")
echo "Detected: $GPU_VENDOR"

if [ "$GPU_VENDOR" = "none" ]; then
    echo "No GPU detected on ${HOST} — skipping."
    exit 0
fi

if [ "$GPU_VENDOR" = "amd" ]; then
    DOCKERFILE="$SAGENT_DIR/Dockerfile.llm-base.rocm"
else
    DOCKERFILE="$SAGENT_DIR/Dockerfile.llm-base.cuda"
fi

if [ ! -f "$DOCKERFILE" ]; then
    echo "ERROR: $DOCKERFILE not found"
    exit 1
fi

# 2. Copy Dockerfile to remote
echo ""
echo "Step 2: Copying Dockerfile.llm-base to ${HOST}..."
$SCP "$DOCKERFILE" "${USER}@${HOST}:/tmp/Dockerfile.llm-base"

# 3. Verify sage-base-gpu exists on remote
echo ""
echo "Step 3: Checking for sage-base-gpu:latest on ${HOST}..."
if ! $SSH "sudo podman image exists sage-base-gpu:latest"; then
    echo "ERROR: sage-base-gpu:latest not found on ${HOST}"
    echo "       Run 'sudo make -C /opt/sagent ensure-podman' on the node first."
    exit 1
fi
echo "sage-base-gpu:latest present"

# 4. Build llm-base on remote
echo ""
echo "Step 4: Building llm-base:latest on ${HOST} (~15 min)..."
$SSH "sudo podman build --network=host -t llm-base:latest -f /tmp/Dockerfile.llm-base /tmp/"

# 5. Verify
echo ""
echo "Step 5: Verifying..."
$SSH "sudo podman image exists llm-base:latest && echo 'OK — llm-base:latest ready' || echo 'FAIL'"

# 6. Cleanup
$SSH "rm -f /tmp/Dockerfile.llm-base"

echo ""
echo "=========================================="
echo "llm-base deployed to ${HOST}"
echo "=========================================="
