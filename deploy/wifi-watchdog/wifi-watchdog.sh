#!/bin/sh
# Brings the Wi-Fi back after NetworkManager gives up on it. After a power cut the Pi boots before the router is
# ready; NetworkManager tries a few times, marks the connection failed and never tries again (2026-12-02: offline
# 14:06 to 21:11, every pull "Temporary failure in name resolution"). Run every minute by wifi-watchdog.timer:
# offline 2 checks in a row -> ask NetworkManager to connect again; offline 5 in a row -> reload the Wi-Fi driver.
STATE=/run/wifi-watchdog.count
if nmcli -t -f STATE general 2>/dev/null | grep -q '^connected'; then rm -f "$STATE"; exit 0; fi
# Wired and working is fine too.
if nmcli -t -f TYPE,STATE device 2>/dev/null | grep -q '^ethernet:connected'; then rm -f "$STATE"; exit 0; fi
n=$(( $(cat "$STATE" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$STATE"
if [ "$n" -ge 5 ] && [ $(( n % 5 )) -eq 0 ]; then
  echo "offline $n min: reloading the Wi-Fi driver"
  modprobe -r brcmfmac_cyw brcmfmac 2>/dev/null; sleep 2; modprobe brcmfmac; sleep 8
fi
if [ "$n" -ge 2 ]; then
  echo "offline $n min: asking NetworkManager to connect"
  nmcli radio wifi on
  conn=$(nmcli -t -f NAME,TYPE connection show | awk -F: '$2=="802-11-wireless"{print $1; exit}')
  [ -n "$conn" ] && nmcli connection up "$conn" ifname wlan0 >/dev/null 2>&1 || nmcli device connect wlan0 >/dev/null 2>&1
fi
exit 0
