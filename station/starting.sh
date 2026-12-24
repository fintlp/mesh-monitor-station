#!/bin/sh
# One line on the display while the system starts, so that you see it is working.
# It writes the whole line again and again, because the display and its text can be set up anew in between.
SCREEN="${SCREEN:-/dev/tty1}"
TURNED="${TURNED:-/etc/mesh-station/display-turned}"
CONSOLE="${CONSOLE:-/sys/class/graphics/fbcon}"
SECONDS_MAX="${SECONDS_MAX:-120}"

say() {
  size="$(stty size < "$SCREEN" 2> /dev/null)" || size=""
  rows="${size% *}"
  columns="${size#* }"
  [ "${rows:-0}" -gt 0 ] && [ "${columns:-0}" -gt 0 ] || { rows=30; columns=100; }
  # A monitor that does not tell its size for a moment gets 1024 x 768 and shows only that corner of a bigger picture.
  [ "$rows" -le 48 ] || rows=48
  [ "$columns" -le 128 ] || columns=128
  left=$(((columns - $2) / 2 + 1))
  [ "$left" -gt 0 ] || left=1
  printf '\033[2J\033[%d;%dH%s' $((rows / 2)) "$left" "$1" > "$SCREEN" 2> /dev/null || true
}

text="Mesh Monitor Station is starting"
dots=""
count=0
while [ "$count" -lt "$SECONDS_MAX" ]; do
  systemctl is-active --quiet mesh-station-kiosk.service && exit 0
  if [ -e "$TURNED" ] && [ "$(cat "$CONSOLE/rotate" 2> /dev/null)" != 2 ]; then
    echo 2 2> /dev/null > "$CONSOLE/rotate_all" || true
  fi
  dots="$dots."
  [ "${#dots}" -le 10 ] || dots="."
  say "$text $dots" $((${#text} + 11))
  count=$((count + 1))
  sleep 1
done
failed="The display did not start. Log in with SSH and run: systemctl status mesh-station-kiosk"
say "$failed" "${#failed}"
