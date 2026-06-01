#!/bin/bash
set -e

# ============================================================
# Sage Hub Setup Script
# Ensures PostgreSQL is installed and configures the database
# ============================================================

echo "========================================"
echo "       Sage Hub - Database Setup       "
echo "========================================"
echo ""

# Configuration
SAGE_DB_NAME="${SAGE_DB_NAME:-sage}"
SAGE_DB_USER="${SAGE_DB_USER:-sage}"
# Generate a random password if none was supplied — no default shipped.
if [ -z "${SAGE_DB_PASS:-}" ]; then
    SAGE_DB_PASS=$(openssl rand -hex 24 2>/dev/null || head -c 32 /dev/urandom | xxd -p)
    GENERATED_PASS=1
fi
SAGE_DB_PORT="${SAGE_DB_PORT:-5432}"

# Detect OS
detect_os() {
    if [[ "$OSTYPE" == "darwin"* ]]; then
        echo "macos"
    elif [[ "$OSTYPE" == "linux-gnu"* ]]; then
        if grep -qi microsoft /proc/version 2>/dev/null; then
            echo "wsl"
        else
            echo "linux"
        fi
    else
        echo "unknown"
    fi
}

OS=$(detect_os)
echo "Detected OS: $OS"

# ----------------
# Install PostgreSQL
# ----------------
install_postgres_macos() {
    echo ""
    echo "📦 Checking for PostgreSQL on macOS..."
    
    if ! command -v brew &> /dev/null; then
        echo "Error: Homebrew is required. Install from https://brew.sh"
        exit 1
    fi
    
    if brew list postgresql@16 &>/dev/null || brew list postgresql &>/dev/null; then
        echo "✓ PostgreSQL already installed via Homebrew"
    else
        echo "Installing PostgreSQL 16 via Homebrew..."
        brew install postgresql@16
    fi
    
    # Ensure PostgreSQL is started
    if ! brew services list | grep -q "postgresql.*started"; then
        echo "Starting PostgreSQL service..."
        brew services start postgresql@16 2>/dev/null || brew services start postgresql 2>/dev/null
    fi
    
    echo "✓ PostgreSQL service is running"
}

install_postgres_linux() {
    echo ""
    echo "📦 Checking for PostgreSQL on Linux..."
    
    if command -v psql &> /dev/null; then
        echo "✓ PostgreSQL already installed"
    else
        echo "Installing PostgreSQL..."
        
        # Detect package manager
        if command -v apt-get &> /dev/null; then
            sudo apt-get update
            sudo apt-get install -y postgresql postgresql-contrib
        elif command -v dnf &> /dev/null; then
            sudo dnf install -y postgresql-server postgresql-contrib
            sudo postgresql-setup --initdb
        elif command -v pacman &> /dev/null; then
            sudo pacman -S --noconfirm postgresql
            sudo -iu postgres initdb -D /var/lib/postgres/data
        else
            echo "Error: Unsupported Linux distribution. Please install PostgreSQL manually."
            exit 1
        fi
    fi
    
    # Ensure PostgreSQL is started
    if command -v systemctl &> /dev/null; then
        sudo systemctl enable postgresql
        sudo systemctl start postgresql
    fi
    
    echo "✓ PostgreSQL service is running"
}

install_postgres_wsl() {
    echo ""
    echo "📦 Setting up PostgreSQL for WSL..."
    
    # WSL can use either native Linux PostgreSQL or connect to Windows PostgreSQL
    # We'll install the Linux version for simplicity
    install_postgres_linux
}

# ----------------
# Configure Database
# ----------------
configure_database() {
    echo ""
    echo "🔧 Configuring Sage database..."
    
    # Check if user exists
    if [[ "$OS" == "macos" ]]; then
        # macOS uses current user as superuser
        PSQL_USER=$(whoami)
        if ! psql -U "$PSQL_USER" postgres -tAc "SELECT 1 FROM pg_roles WHERE rolname='$SAGE_DB_USER'" 2>/dev/null | grep -q 1; then
            echo "Creating database user '$SAGE_DB_USER'..."
            psql -U "$PSQL_USER" postgres -c "CREATE USER $SAGE_DB_USER WITH PASSWORD '$SAGE_DB_PASS';" 2>/dev/null || true
        fi
        
        if ! psql -U "$PSQL_USER" -lqt 2>/dev/null | cut -d \| -f 1 | grep -qw "$SAGE_DB_NAME"; then
            echo "Creating database '$SAGE_DB_NAME'..."
            psql -U "$PSQL_USER" postgres -c "CREATE DATABASE $SAGE_DB_NAME OWNER $SAGE_DB_USER;" 2>/dev/null || true
        fi
    else
        # Linux uses postgres superuser
        if ! sudo -u postgres psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='$SAGE_DB_USER'" 2>/dev/null | grep -q 1; then
            echo "Creating database user '$SAGE_DB_USER'..."
            sudo -u postgres psql -c "CREATE USER $SAGE_DB_USER WITH PASSWORD '$SAGE_DB_PASS';" 2>/dev/null || true
        fi
        
        if ! sudo -u postgres psql -lqt 2>/dev/null | cut -d \| -f 1 | grep -qw "$SAGE_DB_NAME"; then
            echo "Creating database '$SAGE_DB_NAME'..."
            sudo -u postgres psql -c "CREATE DATABASE $SAGE_DB_NAME OWNER $SAGE_DB_USER;" 2>/dev/null || true
        fi
    fi
    
    echo "✓ Database configured"
}

# ----------------
# Run Alembic Migrations
# ----------------
run_migrations() {
    echo ""
    echo "🔄 Running database migrations..."
    
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    SAGE_ROOT="$(dirname "$SCRIPT_DIR")"
    SERVER_DIR="$SAGE_ROOT/sage_server"
    
    DATABASE_URL="postgresql://$SAGE_DB_USER:$SAGE_DB_PASS@localhost:$SAGE_DB_PORT/$SAGE_DB_NAME"
    
    if [ -d "$SERVER_DIR/alembic" ]; then
        cd "$SERVER_DIR"
        
        # Install dependencies if needed
        if ! python3 -c "import alembic" 2>/dev/null; then
            echo "Installing alembic..."
            pip3 install alembic asyncpg sqlalchemy
        fi
        
        export DATABASE_URL
        python3 -m alembic upgrade head
        echo "✓ Migrations applied"
    else
        echo "⚠ Alembic directory not found at $SERVER_DIR/alembic - skipping migrations"
    fi
}

# ----------------
# Print Connection Info
# ----------------
print_info() {
    echo ""
    echo "========================================"
    echo "        Setup Complete!                "
    echo "========================================"
    echo ""
    echo "Database connection details:"
    echo "  Host:     localhost"
    echo "  Port:     $SAGE_DB_PORT"
    echo "  Database: $SAGE_DB_NAME"
    echo "  User:     $SAGE_DB_USER"
    echo "  Password: $SAGE_DB_PASS"
    echo ""
    echo "To start Sage Server with PostgreSQL:"
    echo "  python -m sage_server.main --database-url postgresql://$SAGE_DB_USER:$SAGE_DB_PASS@localhost:$SAGE_DB_PORT/$SAGE_DB_NAME"
    echo ""
    echo "Or set environment variable:"
    echo "  export DATABASE_URL=postgresql://$SAGE_DB_USER:$SAGE_DB_PASS@localhost:$SAGE_DB_PORT/$SAGE_DB_NAME"
    echo ""
}

# ----------------
# Main
# ----------------

case "$OS" in
    macos)
        install_postgres_macos
        ;;
    linux)
        install_postgres_linux
        ;;
    wsl)
        install_postgres_wsl
        ;;
    *)
        echo "Error: Unsupported operating system."
        exit 1
        ;;
esac

configure_database
run_migrations
print_info
