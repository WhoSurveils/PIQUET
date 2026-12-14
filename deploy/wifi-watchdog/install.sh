#!/bin/sh
# Installs the Wi-Fi watchdog on a Pi (or any Linux with NetworkManager). Run: sudo sh deploy/wifi-watchdog/install.sh
set -e
d=$(dirname "$0")
install -m 755 "$d/wifi-watchdog.sh" /usr/local/sbin/wifi-watchdog
install -m 644 "$d/wifi-watchdog.service" "$d/wifi-watchdog.timer" /etc/systemd/system/
# Also never stop retrying on its own (the default gives up after 4 tries).
conn=$(nmcli -t -f NAME,TYPE connection show | awk -F: '$2=="802-11-wireless"{print $1; exit}')
[ -n "$conn" ] && nmcli connection modify "$conn" connection.autoconnect-retries 0 || true
systemctl daemon-reload
systemctl enable --now wifi-watchdog.timer
echo "Wi-Fi watchdog on. See it work: journalctl -u wifi-watchdog"
