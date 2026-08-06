#!/usr/bin/env bash
# Run INSIDE the proot-distro Ubuntu chroot (`proot-distro login ubuntu`):
#   bash /path/to/claude-sleuth/real_estate_agent/scripts/install_ubuntu_deps.sh
set -euo pipefail

echo "== apt update/upgrade =="
apt update && apt upgrade -y

echo "== Installing Python + Playwright's Chromium shared-lib dependencies =="
apt install -y python3 python3-venv python3-pip git \
    libnss3 libnspr4 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 \
    libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 \
    libgbm1 libpango-1.0-0 libcairo2 libasound2 fonts-liberation

REPO_DIR="${1:-$HOME/claude-sleuth}"
if [ ! -d "$REPO_DIR" ]; then
  echo "Repo not found at $REPO_DIR — clone it first, or pass its path as \$1."
  exit 1
fi

cd "$REPO_DIR/real_estate_agent"
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

echo "== Installing Chromium for Playwright (glibc build — this is why we're in the chroot) =="
playwright install --with-deps chromium

echo "== Done. Activate with: source $REPO_DIR/real_estate_agent/.venv/bin/activate =="
