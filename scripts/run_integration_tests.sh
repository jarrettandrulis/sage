#!/bin/bash
# Script to run end-to-end integration tests using podman compose.

set -e

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

echo -e "${YELLOW}Starting integration harness...${NC}"
podman compose -f docker-compose.integration.yml up -d --build

# Ensure cleanup on exit
trap "echo -e '${YELLOW}Stopping integration harness...${NC}'; podman compose -f docker-compose.integration.yml down" EXIT

echo -e "${YELLOW}Waiting for services to be healthy...${NC}"
# We'll let the pytest fixture handle the specific waiting, 
# but a quick check here helps avoid early failures.
attempt=0
max_attempts=30
while ! curl -sf http://localhost:54321/health > /dev/null; do
    attempt=$((attempt+1))
    if [ $attempt -gt $max_attempts ]; then
        echo -e "${RED}Server failed to start within 30 seconds.${NC}"
        podman compose -f docker-compose.integration.yml logs
        exit 1
    fi
    sleep 1
done
echo -e "${GREEN}Server is up!${NC}"

echo -e "${YELLOW}Running integration tests...${NC}"
export PYTHONPATH="."
if pytest tests/integration/test_e2e_flow.py; then
    echo -e "${GREEN}Integration tests PASSED!${NC}"
else
    echo -e "${RED}Integration tests FAILED!${NC}"
    echo -e "${YELLOW}Container Logs:${NC}"
    podman compose -f docker-compose.integration.yml logs
    exit 1
fi
