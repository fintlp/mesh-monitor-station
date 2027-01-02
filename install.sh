#!/bin/bash
# Installs the mesh monitor station on Raspberry Pi OS (64-bit, Lite). Safe to run again.
# Usage: sudo bash install.sh           screen, status and settings. You choose the PIN on the display
#        sudo bash install.sh --flash   also backs up and flashes nodes on USB
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
VERSION="v$(tr -d '[:space:]' < "$HERE/VERSION")"

FLASH=""
UPDATE=""
if [ "${1:-}" = "--flash" ] || [ -d /var/lib/mesh-flash ]; then FLASH="yes"; fi
if [ "${1:-}" = "--update" ]; then UPDATE="yes"; fi  # admin.py calls this from a station update

# The display shows these lines: during the first setup (card/vendor-data) and during a station update (admin.py).
say() { echo "== $*"; }

# A file for the system: RIGHTS FILE PLACE. It goes beside the old one and onto the card first, and then takes its place.
# So a power cut leaves the old file or the new one, never an empty one or a part. /dev/stdin is for what this script writes itself.
put() {
  rm -f "$3.new"  # from a run that was cut off
  install -m "$1" "$2" "$3.new"
  sync "$3.new"
  mv -fT "$3.new" "$3"
}

# A finished folder takes the place of the one before, which may be the one that runs: NEW PLACE. The old one goes last.
put_folder() {
  sync
  if [ ! -e "$2" ]; then
    mv -T "$1" "$2"
  elif ! mv --exchange -T "$1" "$2" 2> /dev/null; then  # not every file system can do that
    rm -rf "$2.old"
    mv -T "$2" "$2.old"
    mv -T "$1" "$2"
  fi
  sync
  rm -rf "$1" "$2.old"
}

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
if [ -z "$UPDATE" ] && systemctl is-active --quiet mesh-station-job.service mesh-station-flash.service; then
  echo "The station is working on something. Wait until it is done."
  exit 1
fi
(cd "$HERE/station" && sha256sum --quiet --check <(sed 's/ /  /' MANIFEST))
(cd "$HERE" && sha256sum --quiet --check <(sed 's/ /  /' station/setup-files.txt))

# A new card without SSH: the pairing with OpenClaw needs SSH, but nobody should get in with a password.
SSH_WAS_OFF=""
if [ ! -f /etc/mesh-station/installed ] && ! systemctl is-enabled --quiet ssh.service 2> /dev/null; then SSH_WAS_OFF="yes"; fi

# The daily updates of the system can hold the lock, above all right after the first start.
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l
say "Looking for the programs that the station needs"
dpkg --force-confold --configure -a  # an earlier run may have been cut off, for example by a power cut
PACKAGES=(python3-venv sudo curl cage chromium fonts-noto-color-emoji fonts-noto-core fonts-noto-cjk openssh-server network-manager unattended-upgrades nftables iproute2 systemd-timesyncd dehydrated alsa-utils)
# With all of them here, this works without the internet, also on the way back. Newer versions come with the updates of the system.
if [ "$(dpkg-query -W -f '${db:Status-Status}\n' "${PACKAGES[@]}" 2> /dev/null | grep -cx installed)" != "${#PACKAGES[@]}" ]; then
  for try in 1 2 3 4 5 6; do
    apt-get update && break
    [ "$try" -lt 6 ] || exit 1
    sleep 20
  done
  say "Downloading and installing the browser and the fonts"
fi
apt-get -o DPkg::Lock::Timeout=900 -o Dpkg::Options::=--force-confold install -y --no-upgrade "${PACKAGES[@]}"

# The libraries, one folder for each set of them, so the ones of the version before stay for the way back. Nothing of the system has changed yet.
say "Installing the libraries for the nodes"
set_of() {
  local lists=("$1/requirements-direct.txt")
  if [ -n "$FLASH" ]; then lists+=("$1/requirements-build.txt" "$1/requirements-flash.txt"); fi
  { python3 -c 'import sys; print(sys.version_info[:2])'; cat "${lists[@]}"; } | sha256sum | cut -c 1-16
}
LIBRARIES="/opt/mesh-station/libraries/$(set_of "$HERE")"
# Are the libraries as pip has installed them? Its lists have a checksum for each file.
whole() {
  python3 -I - "$LIBRARIES" <<'EOF'
import base64, csv, hashlib, sys
from pathlib import Path

top = Path(sys.argv[1])
packages = list(top.glob("lib/python3*/site-packages/[!~]*.dist-info"))
good = (top / "pyvenv.cfg").read_text().strip() and any(place.name.startswith("pip-") for place in packages)
for place in packages:
    lines = list(csv.reader((place / "RECORD").read_text().splitlines()))
    good = good and lines
    for name, want, _ in lines:
        kind, _, value = want.partition("=")
        if value:
            good = good and base64.urlsafe_b64encode(hashlib.new(kind, (place.parent / name).read_bytes()).digest()).decode().rstrip("=") == value
sys.exit(not good)
EOF
}
install -d -m 755 /opt/mesh-station /opt/mesh-station/libraries
whole 2> /dev/null || python3 -m venv --clear "$LIBRARIES"
export PIP_DISABLE_PIP_VERSION_CHECK=1
"$LIBRARIES/bin/pip" install --quiet --require-hashes --only-binary :all: -r "$HERE/requirements-direct.txt"
if [ -n "$FLASH" ]; then
  # esptool comes only as source, so the tool that builds it is pinned too.
  "$LIBRARIES/bin/pip" install --quiet --require-hashes --only-binary :all: -r "$HERE/requirements-build.txt"
  "$LIBRARIES/bin/pip" install --quiet --require-hashes --only-binary :all: --no-binary esptool --no-build-isolation -r "$HERE/requirements-flash.txt"
fi

# From here on the system changes. The mark comes back at the end, so a run that was cut off is noticed.
rm -f /etc/mesh-station/setup-files.txt
sync

if [ -n "$SSH_WAS_OFF" ]; then
  install -d -m 755 /etc/ssh/sshd_config.d
  printf 'PasswordAuthentication no\nKbdInteractiveAuthentication no\n' | put 644 /dev/stdin /etc/ssh/sshd_config.d/00-keys-only.conf
  ssh-keygen -A
  systemctl enable ssh.service
fi

id mesh-station > /dev/null 2>&1 || useradd --system --home-dir /var/lib/mesh-station --shell /bin/sh mesh-station
id mesh-kiosk > /dev/null 2>&1 || useradd --create-home --shell /usr/sbin/nologin mesh-kiosk
for group in video input render; do
  if getent group "$group" > /dev/null; then usermod -a -G "$group" mesh-kiosk; fi
done

install -d -o mesh-station -g mesh-station -m 700 /var/lib/mesh-station
install -d -m 755 /etc/mesh-station /etc/mesh-station/addon /opt/mesh-station/releases

# The program, one folder per version. Root owns it, the station cannot change it.
NEW="/opt/mesh-station/releases/$VERSION"
rm -rf "$NEW.new"
install -d -m 755 "$NEW.new"
install -m 644 "$HERE/station/MANIFEST" "$NEW.new/"
while read -r _ name; do
  install -m 644 "$HERE/station/$name" "$NEW.new/"
done < "$HERE/station/MANIFEST"
put_folder "$NEW.new" "$NEW"
# For "Earlier version", also when the power goes before the end.
BEFORE="$(basename "$(readlink /opt/mesh-station/current || true)")"
CAME="$(cat /opt/mesh-station/came-from 2> /dev/null || true)"
if [ -n "$UPDATE" ] && [ "$CAME" = "$VERSION" ]; then
  :  # admin.py undoes an update that failed: the version that is left now is no way back
elif [ -n "$BEFORE" ] && [ "$BEFORE" != "$VERSION" ]; then
  echo "$BEFORE" | put 644 /dev/stdin /opt/mesh-station/came-from
fi
rm -rf /opt/mesh-station/venv.new  # from a run that was cut off. Until 2026.12.11, venv was the folder itself
ln -s "$LIBRARIES" /opt/mesh-station/venv.new
put_folder /opt/mesh-station/venv.new /opt/mesh-station/venv
sync
ln -sfn "$NEW" /opt/mesh-station/current  # in one step: ln makes the new link beside the old one
sync

# The installer stays beside it, so that "Earlier version" can put the system files of that version back.
KEEP="/opt/mesh-station/setup/$VERSION"
if [ "$HERE" != "$KEEP" ]; then
  rm -rf "$KEEP.new"
  install -d -m 755 /opt/mesh-station/setup "$KEEP.new" "$KEEP.new/system"
  while read -r _ name; do
    install -m 644 "$HERE/$name" "$KEEP.new/$name"
  done < "$HERE/station/setup-files.txt"
  install -m 644 "$HERE/VERSION" "$KEEP.new/"
  ln -s "$NEW" "$KEEP.new/station"
  put_folder "$KEEP.new" "$KEEP"
fi

if [ -n "$FLASH" ]; then
  id mesh-flash > /dev/null 2>&1 || useradd --system --home-dir /var/lib/mesh-flash --shell /usr/sbin/nologin mesh-flash
  install -d -o mesh-flash -g mesh-flash -m 755 /var/lib/mesh-flash
  install -d -o mesh-flash -g mesh-flash -m 700 /var/lib/mesh-flash/backups /var/lib/mesh-flash/firmware
fi

say "Setting up the services and the firewall"
put 755 /dev/stdin /usr/local/sbin/mesh-station-admin <<'EOF'
#!/bin/sh
exec /usr/bin/python3 -I /opt/mesh-station/current/admin.py "$@"
EOF

visudo -cqf "$HERE/system/sudoers"
put 440 "$HERE/system/sudoers" /etc/sudoers.d/mesh-station
install -d -m 755 /etc/ssh/sshd_config.d /etc/chromium/policies/managed
put 644 "$HERE/system/gateway.pam" /etc/pam.d/mesh-station-gateway  # before the SSH settings that name it
put 644 "$HERE/system/sshd.conf" /etc/ssh/sshd_config.d/mesh-station.conf
install -d -m 755 /run/sshd  # missing until SSH has run once, and the test needs it
if ! sshd -t; then
  rm /etc/ssh/sshd_config.d/mesh-station.conf
  echo "The SSH settings were not accepted. Nothing was changed there."
  exit 1
fi
if systemctl is-enabled --quiet ssh.service; then systemctl reload-or-restart ssh || true; fi
put 644 "$HERE/system/kiosk.pam" /etc/pam.d/mesh-station-kiosk
put 644 "$HERE/system/chromium-policy.json" /etc/chromium/policies/managed/mesh-station.json

# Security updates from Debian every day, without a restart.
put 644 /dev/stdin /etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF

# systemd can only allow a kind of device that the kernel knows, also when no node and no speaker is plugged in yet.
printf 'cdc_acm\nusbserial\nsnd\n' | put 644 /dev/stdin /etc/modules-load.d/mesh-station.conf
modprobe -a cdc_acm usbserial snd || true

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

put 644 "$HERE/system/input.rules" /etc/udev/rules.d/90-mesh-station.rules
udevadm control --reload
udevadm trigger --action=change --subsystem-match=input --settle || true

put 644 "$HERE/system/sysctl.conf" /etc/sysctl.d/90-mesh-station.conf
/usr/lib/systemd/systemd-sysctl /etc/sysctl.d/90-mesh-station.conf || true

# More room for the system log, which is in memory only.
install -d -m 755 /etc/systemd/journald.conf.d
if ! cmp -s "$HERE/system/journald.conf" /etc/systemd/journald.conf.d/90-mesh-station.conf; then
  put 644 "$HERE/system/journald.conf" /etc/systemd/journald.conf.d/90-mesh-station.conf
  systemctl restart systemd-journald.service || true  # what is in the log stays there
fi

SSH_PORTS="$(sshd -T | awk '$1 == "port" { print $2 }' | sort -un | paste -sd, -)"
RULES="$(sed "s/SSH_PORTS/${SSH_PORTS:-22}/" "$HERE/system/firewall.nft")"
nft --check -f - <<< "$RULES"
put 644 /dev/stdin /etc/mesh-station/firewall.nft <<< "$RULES"

# The weekly update starts switched on. Later runs of this script keep your choice.
FIRST_TIMER=""
[ -f /etc/systemd/system/mesh-station-update.timer ] || FIRST_TIMER="yes"
for unit in server.service direct.service apps.service certificate.service certificate.timer kiosk.service firewall.service update.service update.timer brightness.service brightness.timer starting.service; do
  put 644 "$HERE/system/mesh-station-$unit" "/etc/systemd/system/mesh-station-$unit"
done
systemctl daemon-reload
systemctl enable mesh-station-firewall.service
systemctl restart mesh-station-firewall.service
systemctl enable --now mesh-station-brightness.timer
if [ -n "$FIRST_TIMER" ]; then systemctl enable --now mesh-station-update.timer; fi

# For the security check: what this script put in place.
sha256sum /etc/sudoers.d/mesh-station /etc/ssh/sshd_config.d/mesh-station.conf /etc/pam.d/mesh-station-kiosk /etc/pam.d/mesh-station-gateway \
  /etc/chromium/policies/managed/mesh-station.json /etc/sysctl.d/90-mesh-station.conf /etc/systemd/journald.conf.d/90-mesh-station.conf /etc/udev/rules.d/90-mesh-station.rules /etc/mesh-station/firewall.nft \
  /etc/apt/apt.conf.d/20auto-upgrades /usr/local/sbin/mesh-station-admin \
  /etc/systemd/system/mesh-station-{server,direct,apps,certificate,kiosk,firewall,update,brightness,starting}.service /etc/systemd/system/mesh-station-update.timer /etc/systemd/system/mesh-station-certificate.timer /etc/systemd/system/mesh-station-brightness.timer \
  | put 644 /dev/stdin /etc/mesh-station/installed

systemctl enable mesh-station-server.service mesh-station-direct.service mesh-station-kiosk.service mesh-station-starting.service
python3 -I "$HERE/system/quiet-start.py"
systemctl set-default graphical.target

# The amateur radios at this station get the program of this version, too. Without a radio, nothing happens here.
bash "$NEW/radio-install.sh" refresh quiet || echo "The page of the radio was not updated."

# The mark of a complete installation, only after everything else is on the card.
sync
put 644 "$HERE/station/setup-files.txt" /etc/mesh-station/setup-files.txt
sync

# Libraries that none of the versions here needs.
NEEDED="$(for setup in /opt/mesh-station/setup/v*/; do set_of "$setup" 2> /dev/null || true; done)"
for folder in /opt/mesh-station/libraries/*/; do
  if ! grep -qx "$(basename "$folder")" <<< "$NEEDED"; then rm -rf "$folder"; fi
done

say "Starting the display"
systemctl restart mesh-station-server.service mesh-station-direct.service
systemctl try-restart mesh-station-apps.service
systemctl restart mesh-station-kiosk.service
echo
/usr/local/sbin/mesh-station-admin security-check || echo "Please fix the lines that start with FIX."
echo
if [ -f /etc/mesh-station/pin.json ]; then
  echo "Done. Tap the cog wheel on the display, then Mesh setup."
else
  echo "Done. Tap SET UP on the display and choose a PIN for the settings."
fi
echo "Is the picture upside down? Run: sudo mesh-station-admin turn-display"
