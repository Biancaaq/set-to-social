#!/usr/bin/env bash
# Run in Ubuntu on DESKTOP-OA2MSTS, as ciobdev. Never pass a token as an argument.
set -euo pipefail
set +x
[[ "$(hostname -s | tr '[:lower:]' '[:upper:]')" == DESKTOP-OA2MSTS && "$(id -un)" == ciobdev ]] ||
  { echo 'Run as ciobdev in Ubuntu on DESKTOP-OA2MSTS.' >&2; exit 1; }
systemctl is-active --quiet set-to-social.service
curl -fsS --max-time 5 http://127.0.0.1:8765/api/health | grep -Eq '"status"[[:space:]]*:[[:space:]]*"ok"'
sudo -v
if ! command -v cloudflared >/dev/null; then
  tmp=$(mktemp -d)
  trap 'rm -f "$tmp/cloudflare.gpg"; rmdir "$tmp"' EXIT
  curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg -o "$tmp/cloudflare.gpg"
  sudo install -m 0644 "$tmp/cloudflare.gpg" /usr/share/keyrings/set-to-social-cloudflare.gpg
  echo 'deb [signed-by=/usr/share/keyrings/set-to-social-cloudflare.gpg] https://pkg.cloudflare.com/cloudflared any main' |
    sudo tee /etc/apt/sources.list.d/set-to-social-cloudflare.list >/dev/null
  sudo apt-get update
  sudo apt-get install -y cloudflared
fi
binary=$(command -v cloudflared)
[[ "$binary" == /usr/bin/cloudflared || "$binary" == /usr/local/bin/cloudflared ]]
cloudflared tunnel run --help | grep -- '--token-file' >/dev/null
dir=/etc/set-to-social-tunnel
unit=set-to-social-tunnel.service
sudo install -d -m 0700 "$dir"
if ! sudo test -s "$dir/token"; then
  read -rsp 'Paste the set-to-social-desktop tunnel token only (hidden): ' token
  echo
  [[ "$token" =~ ^[A-Za-z0-9_+/=-]{80,}$ ]] || { echo 'Invalid token format.' >&2; exit 1; }
  printf '%s' "$token" | sudo sh -c 'umask 077; cat > /etc/set-to-social-tunnel/token'
  unset token
fi
sudo tee "/etc/systemd/system/$unit" >/dev/null <<UNIT
[Unit]
Description=Cloudflare connector for Set-to-Social
After=network-online.target set-to-social.service
Wants=network-online.target set-to-social.service

[Service]
DynamicUser=yes
LoadCredential=tunnel:$dir/token
ExecStart=$binary tunnel --no-autoupdate run --token-file %d/tunnel
Restart=always
RestartSec=10
NoNewPrivileges=yes
ProtectHome=yes
ProtectSystem=strict
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now "$unit"
systemctl is-active "$unit"
