#!/data/data/com.termux/files/usr/bin/bash
# What crond actually invokes (Termux side). Shells into the proot-distro
# Ubuntu chroot to run one episode with the real Python + Playwright env.
#
# Install into crontab with:
#   crontab -e
#   0 7,19 * * * /data/data/com.termux/files/home/claude-sleuth/real_estate_agent/scripts/cron_wrapper.sh

REPO_DIR_IN_CHROOT="/root/claude-sleuth"   # path as seen FROM INSIDE the ubuntu chroot
LOG_FILE="$HOME/re_agent_cron.log"

termux-wake-lock 2>/dev/null || true

proot-distro login ubuntu -- bash -lc "
  cd '$REPO_DIR_IN_CHROOT/real_estate_agent' &&
  source .venv/bin/activate &&
  python3 -m orchestrator.run_episode
" >> "$LOG_FILE" 2>&1

termux-wake-unlock 2>/dev/null || true
