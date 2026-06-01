#!/bin/bash
set -e

# Sage CLI Installer
# ------------------

echo "Installing Sage CLI..."

SOURCE_DIR="$(cd "$(dirname "$0")" && pwd)"
STAGING_DIR="$(mktemp -d)"
cleanup() {
    rm -rf "$STAGING_DIR"
}
trap cleanup EXIT

# Check for Python
if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 is required."
    exit 1
fi

# Detect if sudo is needed for /usr/local/bin
# On Linux/WSL2, we might want to respect ~/.local/bin if it's in the PATH
if [ -w "/usr/local/bin" ]; then
    SUDO=""
    BIN_DIR="/usr/local/bin"
    INSTALL_DIR="/usr/local/lib/sage-cli"
else
    # Fallback to ~/.local/bin and ~/.local/lib
    mkdir -p "$HOME/.local/bin"
    mkdir -p "$HOME/.local/lib/sage-cli"
    SUDO=""
    BIN_DIR="$HOME/.local/bin"
    INSTALL_DIR="$HOME/.local/lib/sage-cli"
    echo "Notice: /usr/local/bin not writable. Installing to $BIN_DIR instead."
fi

echo "Creating installation directory at $INSTALL_DIR..."
mkdir -p "$STAGING_DIR"
cp -R "$SOURCE_DIR/sage_cli" "$STAGING_DIR/"
cp "$SOURCE_DIR/setup.py" "$STAGING_DIR/"
if [ -f "$SOURCE_DIR/requirements.txt" ]; then
    cp "$SOURCE_DIR/requirements.txt" "$STAGING_DIR/"
fi
if [ -f "$SOURCE_DIR/MANIFEST.json" ]; then
    cp "$SOURCE_DIR/MANIFEST.json" "$STAGING_DIR/"
fi

if [ -d "$SOURCE_DIR/sage_api" ]; then
    cp -R "$SOURCE_DIR/sage_api" "$STAGING_DIR/"
elif [ -d "$SOURCE_DIR/../sage_api" ]; then
    cp -R "$SOURCE_DIR/../sage_api" "$STAGING_DIR/"
fi

if [ -d "$SOURCE_DIR/sage_script" ]; then
    cp -R "$SOURCE_DIR/sage_script" "$STAGING_DIR/"
elif [ -d "$SOURCE_DIR/../sage_script" ]; then
    cp -R "$SOURCE_DIR/../sage_script" "$STAGING_DIR/"
fi

find "$STAGING_DIR" -type d \( -name __pycache__ -o -name .pytest_cache -o -name "*.egg-info" -o -name tests \) -prune -exec rm -rf {} +

$SUDO rm -rf "$INSTALL_DIR"
$SUDO mkdir -p "$INSTALL_DIR"
$SUDO cp -R "$STAGING_DIR"/. "$INSTALL_DIR/"

echo "Setting up virtual environment..."
$SUDO python3 -m venv "$INSTALL_DIR/venv"
$SUDO "$INSTALL_DIR/venv/bin/pip" install --upgrade pip
$SUDO "$INSTALL_DIR/venv/bin/pip" install -e "$INSTALL_DIR"

echo "Creating symlink in $BIN_DIR..."
$SUDO ln -sf "$INSTALL_DIR/venv/bin/sage" "$BIN_DIR/sage"

echo ""
echo "=========================================="
echo "Sage CLI installed successfully!"
echo "You can now run 'sage' from anywhere."
echo "=========================================="
sage --help
