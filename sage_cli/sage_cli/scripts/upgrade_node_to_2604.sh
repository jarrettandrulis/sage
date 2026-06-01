#!/usr/bin/env bash
# Upgrade a sagent compute node from Ubuntu 24.04 LTS to 26.04 LTS.
#
# Run as root on each node:
#   sudo bash upgrade_node_to_2604.sh
#
# The script is interactive — do-release-upgrade will prompt for confirmation
# and reboot at the end. Run it from a console/IPMI session or inside `screen`/
# `tmux`, NOT a plain SSH session that might drop mid-upgrade.

set -euo pipefail

log() { printf '\n[upgrade] %s\n' "$*"; }

if [[ "${EUID}" -ne 0 ]]; then
  echo "Must be run as root" >&2
  exit 1
fi

CURRENT="$(lsb_release -rs 2>/dev/null || echo unknown)"
if [[ "${CURRENT}" != "24.04" ]]; then
  echo "Expected Ubuntu 24.04, found ${CURRENT}. Aborting." >&2
  exit 1
fi

# ---- 0. Warn about session ----
if [[ -z "${TMUX:-}" && -z "${STY:-}" && -z "${SAGE_UPGRADE_FORCE:-}" ]]; then
  cat >&2 <<'EOF'
WARNING: not running inside tmux/screen. If your SSH connection drops mid-
upgrade you may end up with a broken node. Re-run inside `tmux` or `screen`,
or set SAGE_UPGRADE_FORCE=1 to override.
EOF
  exit 1
fi

# ---- 1. Stop sagent so the service doesn't fight the upgrade ----
log "Stopping sagent (if installed)"
systemctl stop sagent 2>/dev/null || true
systemctl disable sagent 2>/dev/null || true

# Stop any running sagent containers
if command -v podman >/dev/null 2>&1; then
  log "Stopping podman containers"
  podman ps -q | xargs -r podman stop || true
fi

# ---- 2. Update 24.04 fully before crossing the version boundary ----
log "Refreshing 24.04 packages before release upgrade"
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get -y -o Dpkg::Options::="--force-confdef" -o Dpkg::Options::="--force-confold" upgrade
apt-get -y -o Dpkg::Options::="--force-confdef" -o Dpkg::Options::="--force-confold" dist-upgrade
apt-get -y autoremove
apt-get -y autoclean

# ---- 3. Make sure release-upgrader is present and prompting for LTS ----
log "Ensuring update-manager-core is installed"
apt-get install -y update-manager-core

# Force LTS upgrade prompt (default is 'lts' on LTS already, but be explicit)
sed -i 's/^Prompt=.*/Prompt=lts/' /etc/update-manager/release-upgrades

# ---- 4. Cross the version boundary ----
# 26.04 just released (April 2026). The LTS->LTS path normally opens after
# 26.04.1 (~August 2026). Until then, pass -d to allow the development LTS.
UPGRADE_FLAGS=""
if ! do-release-upgrade -c >/dev/null 2>&1; then
  log "No LTS upgrade offered yet — falling back to do-release-upgrade -d"
  UPGRADE_FLAGS="-d"
fi

log "Starting do-release-upgrade ${UPGRADE_FLAGS}"
do-release-upgrade ${UPGRADE_FLAGS}

# do-release-upgrade typically reboots itself; if it returns, prompt for one.
log "If the system did not reboot, run: sudo reboot"
log "After reboot:"
log "  - Verify with: lsb_release -a   (should show 26.04)"
log "  - Re-enable sagent: sudo systemctl enable --now sagent"
log "  - Rebuild base image: cd /path/to/sagent && sudo make ensure-podman"
