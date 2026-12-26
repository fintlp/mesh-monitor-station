#!/bin/bash
# Adds the page Satellites to a mesh monitor station that is already installed. Safe to run again.
# Usage: sudo bash addons/satellites/install.sh LOCATOR     for example JJ00aa
#        sudo bash addons/satellites/install.sh remove
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
PLACE=/opt/mesh-station/addons/satellites
PAGE=/etc/mesh-station/addons/satellites
SETTINGS=/etc/mesh-station/satellites.json
RUN=/run/mesh-station-satellites
UNIT=mesh-station-satellites.service

if [ "$(id -u)" -ne 0 ]; then
  echo "Run this with sudo."
  exit 1
fi

if [ "${1:-}" = "remove" ]; then
  systemctl disable --now "$UNIT" 2> /dev/null || true
  rm -rf "$PLACE" "$PAGE" /var/lib/mesh-station-satellites
  rm -f "/etc/systemd/system/$UNIT" "$SETTINGS"
  systemctl daemon-reload
  echo "The page Satellites is gone."
  exit 0
fi

if [ ! -f /opt/mesh-station/current/server.py ]; then
  echo "Install the mesh monitor station first."
  exit 1
fi
if ! grep -q "/addons/" /opt/mesh-station/current/server.py; then
  echo "This station is too old for the page Satellites. Update it first."
  exit 1
fi
LOCATOR="${1:-}"
if ! [[ "$LOCATOR" =~ ^[A-Ra-r]{2}[0-9]{2}([A-Xa-x]{2})?$ ]]; then
  echo "Run this again with your Maidenhead locator, for example JJ00aa. It has four or six signs."
  exit 1
fi

install -d -m 755 /opt/mesh-station/addons "$PLACE"
[ -x "$PLACE/venv/bin/python" ] || python3 -m venv "$PLACE/venv"
"$PLACE/venv/bin/pip" install --quiet --require-hashes --only-binary :all: -r "$HERE/requirements.txt"
install -m 644 "$HERE/satellites.py" "$PLACE/"
# Where the station is, is nobody's business: only root can read it, and systemd hands it to the program.
install -m 600 /dev/null "$SETTINGS"
printf '{"locator": "%s"}\n' "$LOCATOR" > "$SETTINGS"
install -m 644 "$HERE/$UNIT" /etc/systemd/system/
systemctl daemon-reload
systemctl enable "$UNIT"
systemctl restart "$UNIT"
# No link "ask": the page has nothing to ask for.
install -d -m 755 /etc/mesh-station/addons "$PAGE"
ln -sfn "$RUN/satellites.json" "$PAGE/addon.json"
install -m 644 "$HERE/addon.js" "$PAGE/"
echo "Done. The page Satellites appears in the bar at the bottom of the display within ten seconds."
echo "If you have installed it before, restart the display: sudo systemctl restart mesh-station-kiosk.service"
