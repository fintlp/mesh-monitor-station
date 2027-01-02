#!/bin/bash
# Adds the page Radio to a mesh monitor station that is already installed. Safe to run again.
# The display does the same behind the PIN: admin.py runs this file for Mesh setup, Add.
# Usage: sudo bash addons/radio/install.sh                     lists the USB devices
#        sudo bash addons/radio/install.sh usb-NAME            shows the radio, and tunes it
#        sudo bash addons/radio/install.sh usb-NAME show       shows the radio only
#        More words behind the name, in any order:
#          number 2           a second radio beside the first one, 3 for a third
#          name "Shack"       what the display calls this radio, at most 16 signs
#          locator IO91WM     your square, for a radio whose GPS hears nothing
#          driver rfoundry1   a radio of the MD-UV380 family with the RadioFoundry firmware, in trial. Without this: the RT-950 Pro with Ferrite
#          beside             the radio stands beside the node of the first mesh, so its stations can go on the map
#        sudo bash addons/radio/install.sh remove              or: remove 2
#        sudo bash addons/radio/install.sh refresh             the program of this version for the radios that are there. Each update of the station does this
#        The word quiet behind the others does not restart the display.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
PLACE=/opt/mesh-station/addons/radio
ETC=/etc/mesh-station
UNITS=/etc/systemd/system
RULES=/etc/udev/rules.d/91-mesh-station-radio.rules
ROOM=$UNITS/mesh-station-radio-room.service
LINK=$UNITS/mesh-station-radio-link.service
# In here is the address of each radio with the RadioFoundry firmware. radio-link.py makes the way to one of them only.
RADIO_ADDRESSES=12.0.0.0/8  # privacy-guard: allow
# With the two meshes, that is as much as has room at the top of the display.
MOST=3
# Each radio has a program of its own. Another one needs some 15 MB, and the display must not run out of memory.
FREE_MB=150
USB=/opt/mesh-station/current/usb.py
# Ferrite on the Radtel RT-950 Pro, and RadioFoundry on the MD-UV380 family. That one shows, and can only be set to APRS.
DRIVERS=(ferrite1 rfoundry1)

if [ "$(id -u)" -ne 0 ]; then
  echo "Run this with sudo."
  exit 1
fi
if [ ! -f /opt/mesh-station/current/plain.py ]; then
  echo "Install the mesh monitor station first."
  exit 1
fi

# Where the things of one radio are. The first one has no number, so it goes on as before there were several.
places() {
  local end=""
  PAGE="$ETC/addon"
  if [ "$1" -gt 1 ]; then
    end="-$1"
    PAGE="$ETC/addons/radio$end"
  fi
  SETTINGS="$ETC/radio$end.json"
  RUN="/run/mesh-station-radio$end"
  ALBUM="/var/lib/mesh-station-radio$end"
  UNIT="mesh-station-radio$end.service"
}

QUIET=""
if [ "$#" -gt 0 ] && [ "${!#}" = "quiet" ]; then
  QUIET="yes"
  set -- "${@:1:$#-1}"
fi

# A file goes beside the old one and onto the card first, and then takes its place, as in install.sh of the station.
put() {
  rm -f "$2.new"  # from a run that was cut off
  install -m 644 "$1" "$2.new"
  sync "$2.new"
  mv -fT "$2.new" "$2"
}

restart_display() {
  if [ -z "$QUIET" ]; then systemctl restart mesh-station-kiosk.service; fi
}

installed() {
  local n
  for n in $(seq "$MOST"); do
    places "$n"
    if [ -f "$SETTINGS" ]; then echo "$n"; fi
  done
}

number() {
  if ! [[ "$1" =~ ^[1-9]$ ]] || [ "$1" -gt "$MOST" ]; then
    echo "The number of a radio is 1 to $MOST."
    exit 1
  fi
}

# The program, the pages and the services. All radios share one program, so each of them gets the new version.
# The program stays in its own folder: with an earlier version of the station, which has no radio in it, the radios go on.
put_in_place() {
  local n name
  install -d -m 755 /opt/mesh-station/addons "$PLACE"
  rm -rf "$PLACE/drivers" "$PLACE/aprs.py" "$PLACE/pictures.py" "$PLACE/settings.py"  # what an earlier version of this script has put there
  for name in radio radio-aprs radio-pictures radio-settings radio-sound radio-afsk radio-net radio-link "${DRIVERS[@]/#/radio-}" plain usb; do
    put "$HERE/$name.py" "$PLACE/$name.py"
  done
  guard
  for n in $(installed); do
    places "$n"
    install -d -m 755 "$ETC/addons" "$PAGE"
    put "$HERE/radio.js" "$PAGE/addon.js"
    ln -sfn "$RUN/radio.json" "$PAGE/addon.json"
    # This link is the only way from the page to the program. Without it, the station takes no wish.
    ln -sfn "$RUN" "$PAGE/ask"
    # The pictures that the radio has received by SSTV. An older station does not hand them to the page.
    ln -sfn "$ALBUM" "$PAGE/pictures"
    if [ "$n" = 1 ]; then
      put "$HERE/radio.service" "$UNITS/$UNIT"
    else
      # The same service with the number at the end of its folders, and for the program.
      sed -e "s#/radio\.py\$#& $n#" -e "s#=mesh-station-radio\$#&-$n#" "$HERE/radio.service" | put /dev/stdin "$UNITS/$UNIT"
    fi
    # A radio that can be a network adapter on USB: its program lives in the closed room for it, and may speak to the radio there.
    if grep -q "\"driver\": \"rfoundry1\"" "$SETTINGS"; then
      sed -i -e "s/^RestrictAddressFamilies=AF_UNIX\$/& AF_INET/" -e "s#^PrivateNetwork=yes\$#NetworkNamespacePath=/run/netns/mesh-station-radio-$n\nIPAddressDeny=any\nIPAddressAllow=$RADIO_ADDRESSES#" \
        -e "s/^After=.*/& mesh-station-radio-room.service\nRequires=mesh-station-radio-room.service/" "$UNITS/$UNIT"
      sync "$UNITS/$UNIT"
    fi
    systemctl daemon-reload
    systemctl enable "$UNIT"
    systemctl restart "$UNIT"
  done
}

# Only with such a radio, this computer keeps its adapter away from everything else, see radio-link.py. This comes before the programs.
# It goes with the last one, but not while the radio still is an adapter: everything could use it then.
guard() {
  local n wanted=""
  for n in $(installed); do
    places "$n"
    if grep -q "\"driver\": \"rfoundry1\"" "$SETTINGS"; then wanted="yes"; fi
  done
  if [ -n "$wanted" ]; then
    put "$HERE/radio-room.service" "$ROOM"
    put "$HERE/radio-link.service" "$LINK"
    systemctl daemon-reload
    systemctl enable "${ROOM##*/}" "${LINK##*/}"
    systemctl start "${ROOM##*/}"
    put "$HERE/radio-link.rules" "$RULES"
    udevadm control --reload || true
    # It can be plugged in already.
    systemctl restart "${LINK##*/}" || true
  elif [ -e "$RULES" ] || [ -e "$LINK" ] || [ -e "$ROOM" ]; then
    if ! python3 -I "$PLACE/radio-link.py" empty; then
      echo "A radio still is a network adapter here, so the lock around it stays. It is switched off for everything here. Switch this radio off, and the lock goes with the next update of the station, or with: sudo bash $HERE/radio-install.sh refresh"
      return
    fi
    rm -f "$RULES"
    udevadm control --reload || true
    systemctl disable --now "${LINK##*/}" "${ROOM##*/}" 2> /dev/null || true
    rm -f "$LINK" "$ROOM"
    systemctl daemon-reload
    for n in $(seq 0 "$MOST"); do ip netns delete "mesh-station-radio-$n" 2> /dev/null || true; done
  fi
}

# After the last radio nothing stays, except for the lock as long as it is needed.
# The middle of the map that somebody has chosen stays, in radio-place.json, too. It is not of a radio.
tidy() {
  guard
  if [ -n "$(installed)" ]; then return; fi
  if [ -e "$RULES" ]; then
    find "$PLACE" -mindepth 1 ! -name radio-link.py -delete
  else
    rm -rf "$PLACE"
  fi
}

if [ "${1:-}" = "refresh" ]; then
  if [ -n "$(installed)" ]; then
    put_in_place
    restart_display
  else
    tidy
  fi
  exit 0
fi

if [ "${1:-}" = "remove" ]; then
  NUMBER="${2:-1}"
  number "$NUMBER"
  places "$NUMBER"
  systemctl disable --now "$UNIT" 2> /dev/null || true
  rm -f "$UNITS/$UNIT" "$SETTINGS"
  if [ "$NUMBER" -gt 1 ]; then
    rm -rf "$PAGE"
  elif grep -qi "The page Radio" "$PAGE/addon.js" 2> /dev/null; then
    rm -f "$PAGE/addon.js" "$PAGE/addon.json" "$PAGE/ask" "$PAGE/pictures"
  fi
  rm -rf "$ALBUM"
  systemctl daemon-reload
  tidy
  restart_display
  echo "The page of this radio is gone."
  exit 0
fi

DEVICE="${1:-}"
TUNE=true
LOCATOR=""
BESIDE=false
NUMBER=1
NAME=""
DRIVER=""
shift || true
while [ "$#" -gt 0 ]; do
  case "$1" in
    show) TUNE=false ;;
    beside) BESIDE=true ;;
    number)
      NUMBER="${2:-}"
      number "$NUMBER"
      shift ;;
    name)
      NAME="${2:-}"
      if ! [[ "$NAME" =~ ^[A-Za-z0-9][A-Za-z0-9\ ._-]{0,15}$ ]]; then
        echo "The name has 1 to 16 signs: letters, digits, spaces, dots and hyphens."
        exit 1
      fi
      shift ;;
    driver)
      DRIVER="${2:-}"
      if ! printf '%s\n' "${DRIVERS[@]}" | grep -qxF -- "$DRIVER"; then
        echo "The driver is one of: ${DRIVERS[*]}."
        exit 1
      fi
      shift ;;
    locator)
      LOCATOR="${2:-}"
      if ! [[ "$LOCATOR" =~ ^[A-R]{2}[0-9]{2}[A-X]{2}$ ]]; then
        echo "The locator has six signs in capitals, like IO91WM."
        exit 1
      fi
      shift ;;
    *) echo "After the name come only the words show, beside, number, name, driver, or locator with your square."; exit 1 ;;
  esac
  shift
done
if [ ! -f "$USB" ] || ! grep -q "nameOf" /opt/mesh-station/current/panel.js; then
  echo "This station is too old for the page Radio. Update it first."
  exit 1
fi
if [ -z "$DEVICE" ]; then
  echo "Connect the radio and run this again with its name:"
  python3 -I "$USB"
  exit 1
fi
# A cable without a serial number gets the name of its socket here. A mesh would talk to the radio in another language, so its device is refused.
OTHERS=()
for n in $(installed); do
  places "$n"
  if [ "$n" != "$NUMBER" ]; then OTHERS+=("$SETTINGS"); fi
done
DEVICE="$(python3 -I "$USB" pick "$DEVICE" "$ETC/sources.json" "$ETC/more-sources.json" "${OTHERS[@]}")" || exit 1

places "$NUMBER"
if [ "$NUMBER" = 1 ] && [ -e "$PAGE/addon.js" ] && ! grep -qi "The page Radio" "$PAGE/addon.js"; then
  echo "The station has another add-on without a name, and there is room for one of these."
  exit 1
fi
if [ -f "$SETTINGS" ]; then
  # Another cable for the same number is a new cable, or somebody has forgotten to say that this is one more radio.
  OLD="$(sed -n 's/.*"device": "\([^"]*\)".*/\1/p' "$SETTINGS")"
  OLD="$(python3 -I "$USB" pick "$OLD" 2> /dev/null || true)"
  if [ -n "$OLD" ] && [ "$OLD" != "$DEVICE" ]; then
    echo "Radio $NUMBER is still connected with another cable. For one more radio, put the words number 2 behind the name of the cable."
    echo "If this is the new cable of the same radio, pull the old one out first."
    exit 1
  fi
elif [ "$NUMBER" -gt 1 ]; then
  FREE="$(awk '/^MemAvailable:/ {print int($2 / 1024)}' /proc/meminfo)"
  if [ "$FREE" -lt "$FREE_MB" ]; then
    echo "Only $FREE MB of memory are free, and one more radio needs $FREE_MB MB, so that the display goes on well."
    exit 1
  fi
fi

# Said once, the kind of radio stays until the radio is removed.
if [ -z "$DRIVER" ]; then
  DRIVER="$(sed -n 's/.*"driver": "\([a-z0-9]*\)".*/\1/p' "$SETTINGS" 2> /dev/null || true)"
  DRIVER="${DRIVER:-ferrite1}"
fi
printf '{"device": "%s", "driver": "%s", "tune": %s, "locator": "%s", "here": %s, "name": "%s"}\n' "$DEVICE" "$DRIVER" "$TUNE" "$LOCATOR" "$BESIDE" "$NAME" > "$SETTINGS"
chmod 644 "$SETTINGS"
# Whoever runs this has just said which radio is on this cable.
rm -f "$ALBUM/unit.json"
put_in_place
restart_display
case "$DEVICE" in
  *@*) echo "This cable has no serial number of its own, so the station knows it by its USB socket. Leave it in this one, or run this again after you have moved it." ;;
esac
echo "Done. The radio has a page on the display."
