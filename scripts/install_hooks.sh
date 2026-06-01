#!/bin/bash
# Script to install project Git hooks.

set -e

HOOKS_DIR=".git/hooks"
PRE_COMMIT_HOOK="$HOOKS_DIR/pre-commit"

if [ ! -d ".git" ]; then
    echo "Error: Not a git repository."
    exit 1
fi

echo "Installing pre-commit hook..."

cat > "$PRE_COMMIT_HOOK" << 'EOF'
#!/bin/bash
# Sage Pre-Commit Hook
# Runs the full integrity check suite before allowing a commit.

echo "Running pre-commit integrity checks..."

# Run check.sh from root
./check.sh

RESULT=$?

if [ $RESULT -ne 0 ]; then
    echo ""
    echo "Error: Integrity checks failed. Please fix issues before committing."
    echo "You can bypass this with --no-verify, but it is not recommended."
    exit 1
fi

exit 0
EOF

chmod +x "$PRE_COMMIT_HOOK"

echo "Pre-commit hook installed successfully at $PRE_COMMIT_HOOK"
