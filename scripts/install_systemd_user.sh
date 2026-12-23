#!/usr/bin/env bash
# Installs the dormant systemd --user timer for the pipeline.
# This script is NOT executed automatically. Review it first, then run it yourself.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
ENV_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/wpi"

mkdir -p "$UNIT_DIR" "$ENV_DIR"
install -m 644 "$REPO_DIR/systemd/wpi-pipeline.service" "$UNIT_DIR/wpi-pipeline.service"
install -m 644 "$REPO_DIR/systemd/wpi-pipeline.timer" "$UNIT_DIR/wpi-pipeline.timer"

if [ ! -f "$ENV_DIR/wpi.env" ]; then
  install -m 600 "$REPO_DIR/.env.example" "$ENV_DIR/wpi.env"
  echo "Created $ENV_DIR/wpi.env (mode 600) from .env.example — fill in values as needed."
fi

systemctl --user daemon-reload
systemctl --user enable --now wpi-pipeline.timer
echo "Installed. Check with: systemctl --user list-timers wpi-pipeline.timer"
echo "Logs: journalctl --user -u wpi-pipeline.service -n 50"
