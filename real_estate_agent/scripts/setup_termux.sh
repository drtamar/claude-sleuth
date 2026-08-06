#!/data/data/com.termux/files/usr/bin/bash
# One-time Termux-side bootstrap: installs proot-distro + cron, and creates
# an Ubuntu chroot to host Python + Playwright (Playwright's Chromium build
# needs glibc; Termux itself is Bionic libc and can't run it directly).
#
# Run this IN TERMUX (not inside proot-distro):
#   bash real_estate_agent/scripts/setup_termux.sh
set -euo pipefail

echo "== Updating Termux packages =="
pkg update -y && pkg upgrade -y

echo "== Installing proot-distro, git, cron, termux-services, termux-api =="
pkg install -y proot-distro git python cronie termux-services termux-api

echo "== Enabling crond =="
sv-enable crond || true

if ! proot-distro list 2>/dev/null | grep -q "ubuntu.*installed"; then
  echo "== Installing Ubuntu chroot via proot-distro (this downloads ~500MB) =="
  proot-distro install ubuntu
else
  echo "== Ubuntu chroot already installed, skipping =="
fi

cat <<'EOF'

Termux-side setup done. Next steps:

1. Enter the chroot and install the Python/Playwright environment:
     proot-distro login ubuntu
     bash /path/to/claude-sleuth/real_estate_agent/scripts/install_ubuntu_deps.sh

2. One-time logins (inside the chroot, see real_estate_agent/README.md):
     python3 scripts/facebook_login_setup.py   # needs a display, see README
     python3 scripts/telegram_login_setup.py

3. Seed starter sources:
     python3 scripts/seed_sources.py

4. Wire up cron (back in Termux, not the chroot):
     chmod +x real_estate_agent/scripts/cron_wrapper.sh
     crontab -e
     # add: 0 7,19 * * * /data/data/com.termux/files/home/claude-sleuth/real_estate_agent/scripts/cron_wrapper.sh

5. Battery/Doze can delay cron timing on Android — see the README's
   termux-wake-lock / termux-job-scheduler notes if runs are unreliable.
EOF
