#!/bin/bash
# Installs the mesh monitor station on Raspberry Pi OS (64-bit, Lite). Safe to run again.
# Usage: sudo bash install.sh           screen, status and settings
#        sudo bash install.sh --flash   also backs up and flashes nodes on USB
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
VERSION="v$(tr -d '[:space:]' < "$HERE/VERSION")"

FLASH=""
if [ "${1:-}" = "--flash" ] || [ -d /var/lib/mesh-flash ]; then FLASH="yes"; fi

if [ "$(id -u)" -ne 0 ]; then
  echo "Run this with sudo."
  exit 1
fi
if [ "$(dpkg --print-architecture)" != "arm64" ] && [ "${ANY_ARCH:-}" != "yes" ]; then
  echo "This needs the 64-bit Raspberry Pi OS."
  exit 1
fi
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 13))'; then
  echo "This needs Raspberry Pi OS based on Debian 13 (Trixie) or newer."
  exit 1
fi
if systemctl is-active --quiet mesh-station-job.service mesh-station-flash.service; then
  echo "The station is working on something. Wait until it is done."
  exit 1
fi
(cd "$HERE/station" && sha256sum --quiet --check <(sed 's/ /  /' MANIFEST))

apt-get update
apt-get install -y python3-venv sudo curl cage chromium fonts-noto-color-emoji fonts-noto-core fonts-noto-cjk openssh-server network-manager unattended-upgrades nftables iproute2 systemd-timesyncd

id mesh-station > /dev/null 2>&1 || useradd --system --home-dir /var/lib/mesh-station --shell /bin/sh mesh-station
id mesh-kiosk > /dev/null 2>&1 || useradd --create-home --shell /usr/sbin/nologin mesh-kiosk
for group in video input render; do
  if getent group "$group" > /dev/null; then usermod -a -G "$group" mesh-kiosk; fi
done

install -d -o mesh-station -g mesh-station -m 700 /var/lib/mesh-station
install -d -m 755 /etc/mesh-station /etc/mesh-station/addon /opt/mesh-station /opt/mesh-station/releases

# The program, one folder per version. Root owns it, the station cannot change it.
NEW="/opt/mesh-station/releases/$VERSION"
rm -rf "$NEW.new"
install -d -m 755 "$NEW.new"
install -m 644 "$HERE/station/MANIFEST" "$NEW.new/"
while read -r _ name; do
  install -m 644 "$HERE/station/$name" "$NEW.new/"
done < "$HERE/station/MANIFEST"
rm -rf "$NEW"
mv "$NEW.new" "$NEW"
ln -sfn "$NEW" /opt/mesh-station/current

[ -x /opt/mesh-station/venv/bin/python ] || python3 -m venv /opt/mesh-station/venv
/opt/mesh-station/venv/bin/pip install --quiet --require-hashes --only-binary :all: -r "$HERE/requirements-direct.txt"

if [ -n "$FLASH" ]; then
  id mesh-flash > /dev/null 2>&1 || useradd --system --home-dir /var/lib/mesh-flash --shell /usr/sbin/nologin mesh-flash
  install -d -o mesh-flash -g mesh-flash -m 755 /var/lib/mesh-flash
  install -d -o mesh-flash -g mesh-flash -m 700 /var/lib/mesh-flash/backups /var/lib/mesh-flash/firmware
  # esptool comes only as source, so the tool that builds it is pinned too.
  /opt/mesh-station/venv/bin/pip install --quiet --require-hashes --only-binary :all: -r "$HERE/requirements-build.txt"
  /opt/mesh-station/venv/bin/pip install --quiet --require-hashes --only-binary :all: --no-binary esptool --no-build-isolation -r "$HERE/requirements-flash.txt"
fi

cat > /usr/local/sbin/mesh-station-admin <<'EOF'
#!/bin/sh
exec /usr/bin/python3 -I /opt/mesh-station/current/admin.py "$@"
EOF
chmod 755 /usr/local/sbin/mesh-station-admin

visudo -cqf "$HERE/system/sudoers"
install -m 440 "$HERE/system/sudoers" /etc/sudoers.d/mesh-station
install -d -m 755 /etc/ssh/sshd_config.d /etc/chromium/policies/managed
install -m 644 "$HERE/system/sshd.conf" /etc/ssh/sshd_config.d/mesh-station.conf
if ! sshd -t; then
  rm /etc/ssh/sshd_config.d/mesh-station.conf
  echo "The SSH settings were not accepted. Nothing was changed there."
  exit 1
fi
systemctl reload ssh || true
install -m 644 "$HERE/system/kiosk.pam" /etc/pam.d/mesh-station-kiosk
install -m 644 "$HERE/system/chromium-policy.json" /etc/chromium/policies/managed/mesh-station.json

# Security updates from Debian every day, without a restart.
cat > /etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF

# systemd can only allow a kind of device that the kernel knows, also when no node is plugged in yet.
printf 'cdc_acm\nusbserial\n' > /etc/modules-load.d/mesh-station.conf
modprobe -a cdc_acm usbserial || true

# Services that a station does not need. Off, and nothing can start them.
for unit in bluetooth.service hciuart.service ModemManager.service; do
  systemctl disable --now "$unit" 2> /dev/null || true
  systemctl mask "$unit"
done
# Raspberry Pi Connect runs per user, so its units are masked for all users.
for package in rpi-connect rpi-connect-lite; do
  for unit in $(dpkg -L "$package" 2> /dev/null | sed -n 's#^\(/usr\)\?/lib/systemd/user/\([^/]*\.\(service\|path\|socket\|timer\)\)$#\2#p'); do
    systemctl --global mask "$unit"
  done
done
pkill -x rpi-connectd || true

install -m 644 "$HERE/system/input.rules" /etc/udev/rules.d/90-mesh-station.rules
udevadm control --reload
udevadm trigger --action=change --subsystem-match=input --settle || true

install -m 644 "$HERE/system/sysctl.conf" /etc/sysctl.d/90-mesh-station.conf
/usr/lib/systemd/systemd-sysctl /etc/sysctl.d/90-mesh-station.conf || true

SSH_PORTS="$(sshd -T | awk '$1 == "port" { print $2 }' | sort -un | paste -sd, -)"
sed "s/SSH_PORTS/${SSH_PORTS:-22}/" "$HERE/system/firewall.nft" > /etc/mesh-station/firewall.nft
chmod 644 /etc/mesh-station/firewall.nft
nft --check -f /etc/mesh-station/firewall.nft

# The weekly update starts switched on. Later runs of this script keep your choice.
FIRST_TIMER=""
[ -f /etc/systemd/system/mesh-station-update.timer ] || FIRST_TIMER="yes"
for unit in server.service direct.service kiosk.service firewall.service update.service update.timer brightness.service brightness.timer starting.service; do
  install -m 644 "$HERE/system/mesh-station-$unit" /etc/systemd/system/
done
systemctl daemon-reload
systemctl enable mesh-station-firewall.service
systemctl restart mesh-station-firewall.service
systemctl enable --now mesh-station-brightness.timer
if [ -n "$FIRST_TIMER" ]; then systemctl enable --now mesh-station-update.timer; fi

# For the security check: what this script put in place.
sha256sum /etc/sudoers.d/mesh-station /etc/ssh/sshd_config.d/mesh-station.conf /etc/pam.d/mesh-station-kiosk \
  /etc/chromium/policies/managed/mesh-station.json /etc/sysctl.d/90-mesh-station.conf /etc/udev/rules.d/90-mesh-station.rules /etc/mesh-station/firewall.nft \
  /etc/apt/apt.conf.d/20auto-upgrades /usr/local/sbin/mesh-station-admin \
  /etc/systemd/system/mesh-station-{server,direct,kiosk,firewall,update,brightness,starting}.service /etc/systemd/system/mesh-station-update.timer /etc/systemd/system/mesh-station-brightness.timer \
  > /etc/mesh-station/installed
chmod 644 /etc/mesh-station/installed

systemctl enable mesh-station-server.service mesh-station-direct.service mesh-station-kiosk.service mesh-station-starting.service
python3 -I "$HERE/system/quiet-start.py"
systemctl set-default graphical.target

if [ ! -f /etc/mesh-station/pin.json ]; then
  echo "Choose a PIN for the settings screen."
  /usr/local/sbin/mesh-station-admin set-pin
fi

systemctl restart mesh-station-server.service mesh-station-direct.service
systemctl restart mesh-station-kiosk.service
echo
/usr/local/sbin/mesh-station-admin security-check || echo "Please fix the lines that start with FIX."
echo
echo "Done. Tap the cog wheel on the display, then Mesh setup."
echo "Is the picture upside down? Run: sudo mesh-station-admin turn-display"
