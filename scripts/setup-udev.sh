#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONF="$ROOT/config/cutters.conf"
RULE="/etc/udev/rules.d/99-vevor-linux-cutter.rules"

echo "Detected likely cutter/printer USB devices:"
lsusb
echo

TMP="$(mktemp)"

echo '# vevor-linux-cutter supported USB cutters' > "$TMP"

while IFS='|' read -r name vid pid; do
  [[ -z "${name:-}" || "$name" =~ ^# ]] && continue
  echo "# $name" >> "$TMP"
  echo "SUBSYSTEM==\"usb\", ATTR{idVendor}==\"$vid\", ATTR{idProduct}==\"$pid\", MODE=\"0666\", TAG+=\"uaccess\"" >> "$TMP"
done < "$CONF"

sudo cp "$TMP" "$RULE"
rm "$TMP"

sudo udevadm control --reload-rules
sudo udevadm trigger

echo
echo "Installed $RULE"
echo "Power-cycle or unplug/replug the cutter."
