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
apt-get install -y python3-venv sudo curl cage chromium openssh-server network-manager unattended-upgrades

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

for unit in server direct kiosk; do
  install -m 644 "$HERE/system/mesh-station-$unit.service" /etc/systemd/system/
done
systemctl daemon-reload
systemctl enable mesh-station-server.service mesh-station-direct.service mesh-station-kiosk.service
systemctl set-default graphical.target

if [ ! -f /etc/mesh-station/pin.json ]; then
  echo "Choose a PIN for the settings screen."
  /usr/local/sbin/mesh-station-admin set-pin
fi

systemctl restart mesh-station-server.service mesh-station-direct.service
systemctl restart mesh-station-kiosk.service
echo "Done. Tap the cog wheel on the display, then Mesh setup."
