#!/bin/bash
# Sage Local Automation Suite - Check Script
# Orchestrates linting, type checking, and testing across all components.

set -e

RELEASE_MODE=false
if [[ "$*" == *"--release"* ]]; then
    RELEASE_MODE=true
fi

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo -e "${BLUE}╔══════════════════════════════════════════════════════╗${NC}"
echo -e "${BLUE}║           Sage Project Integrity Check               ║${NC}"
echo -e "${BLUE}╚══════════════════════════════════════════════════════╝${NC}"

# 1. Environment Check
echo -e "\n${YELLOW}Step 1: Environment Check${NC}"
CHECK_TOOLS=("black" "flake8" "mypy" "pytest")
for tool in "${CHECK_TOOLS[@]}"; do
    if ! command -v $tool &> /dev/null; then
        echo -e "${RED}[FAIL] $tool not found. Please install it.${NC}"
        exit 1
    fi
done
echo -e "${GREEN}[PASS] All quality tools found.${NC}"

# 2. Component Discovery
COMPONENTS=("sage_server" "sage_store" "sagent" "sage_cli" "sage_api" "sage_packager" "sage_script")
echo -e "\n${YELLOW}Step 2: Component Discovery${NC}"
AVAILABLE_COMPONENTS=()
for comp in "${COMPONENTS[@]}"; do
    if [ -d "$comp" ]; then
        echo -e "  - Found component: ${BLUE}$comp${NC}"
        AVAILABLE_COMPONENTS+=("$comp")
    else
        echo -e "  - ${RED}Missing component: $comp${NC}"
    fi
done

# 3. Formatting Checks (black)
echo -e "\n${YELLOW}Step 3: Formatting Checks${NC}"
for comp in "${AVAILABLE_COMPONENTS[@]}"; do
    echo -n "  - Checking $comp... "
    if black --check "$comp" &> /dev/null; then
        echo -e "${GREEN}[OK]${NC}"
    else
        echo -e "${RED}[FAIL]${NC}"
        echo -e "    Run 'black $comp' to fix."
        exit 1
    fi
done

# 4. Linting (flake8)
echo -e "\n${YELLOW}Step 4: Linting (flake8)${NC}"
for comp in "${AVAILABLE_COMPONENTS[@]}"; do
    echo -n "  - Linting $comp... "
    if flake8 "$comp" &> /dev/null; then
        echo -e "${GREEN}[OK]${NC}"
    else
        echo -e "${RED}[FAIL]${NC}"
        echo -e "    Run 'flake8 $comp' to see errors."
        exit 1
    fi
done

# 5. Type Checking (mypy)
echo -e "\n${YELLOW}Step 5: Type Checking (mypy)${NC}"
for comp in "${AVAILABLE_COMPONENTS[@]}"; do
    echo -n "  - Checking $comp... "
    if mypy "$comp" &> /dev/null; then
        echo -e "${GREEN}[OK]${NC}"
    else
        echo -e "${RED}[FAIL]${NC}"
        echo -e "    Run 'mypy $comp' to see errors."
        exit 1
    fi
done

# 6. Unit Testing (pytest)
echo -e "\n${YELLOW}Step 6: Unit Testing (pytest)${NC}"
# Components with tests
TESTABLE_COMPONENTS=("sage_server" "sage_store" "sagent" "sage_cli" "sage_api" "sage_script")
export PYTHONPATH=".:sage_server:sage_store:sage_cli:sagent:sage_api:sage_script:sage_packager"

for comp in "${TESTABLE_COMPONENTS[@]}"; do
    if [ -d "$comp/tests" ]; then
        echo -n "  - Testing $comp... "
        if pytest "$comp/tests" &> /dev/null; then
            echo -e "${GREEN}[OK]${NC}"
        else
            echo -e "${RED}[FAIL]${NC}"
            echo -e "    Run 'pytest $comp/tests' to see failures."
            exit 1
        fi
    fi
done

# 7. API Alignment Verification
echo -e "\n${YELLOW}Step 7: API Alignment Verification${NC}"
if ./scripts/verify_api_alignment.py &> /dev/null; then
    echo -e "${GREEN}[PASS] Implementation aligns with sage_api specs.${NC}"
else
    echo -e "${RED}[FAIL] API alignment check failed.${NC}"
    echo -e "    Run './scripts/verify_api_alignment.py' to see details."
    exit 1
fi

echo -e "\n${GREEN}All project integrity checks passed!${NC}"

if [ "$RELEASE_MODE" = true ]; then
    echo -e "\n${YELLOW}Step 8: Version Increment${NC}"
    python3 scripts/increment_version.py
    echo -e "${GREEN}[PASS] Project version incremented.${NC}"
fi
