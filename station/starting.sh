#!/bin/sh
# The first picture while the system starts: starting.py paints it, and this ends it when the browser takes over.
# Only when the display does not start at all, a line of text says so. It does not need anything that can be missing.
SCREEN="${SCREEN:-/dev/tty1}"
TURNED="${TURNED:-/etc/mesh-station/display-turned}"
CONSOLE="${CONSOLE:-/sys/class/graphics/fbcon}"
PAINTER="${PAINTER:-/opt/mesh-station/current/starting.py}"
SECONDS_MAX="${SECONDS_MAX:-120}"

say() {
  size="$(stty size < "$SCREEN" 2> /dev/null)" || size=""
  rows="${size% *}"
  columns="${size#* }"
  [ "${rows:-0}" -gt 0 ] && [ "${columns:-0}" -gt 0 ] || { rows=30; columns=100; }
  # A monitor that does not tell its size for a moment gets 1024 x 768 and shows only that corner of a bigger picture.
  [ "$rows" -le 48 ] || rows=48
  [ "$columns" -le 128 ] || columns=128
  column=1
  [ "$columns" -le "${#1}" ] || column=$(((columns - ${#1}) / 2 + 1))
  printf '\033[2J\033[%d;%dH%s' $((rows / 2 - 1)) "$column" "$1" > "$SCREEN" 2> /dev/null || true
}

# Some systems switch the display on only for the first text. So this is a black dot on black, and then nothing.
printf '\033[?25l\033[30m.\033[0m\033[2J' > "$SCREEN" 2> /dev/null || true
/usr/bin/python3 -IS "$PAINTER" &
painter=$!

seconds=0
while [ "$seconds" -lt "$SECONDS_MAX" ]; do
  if systemctl is-active --quiet mesh-station-kiosk.service; then
    sleep 10 # the display program needs a moment. It has a memory of its own, so this picture cannot get in its way
    kill "$painter" 2> /dev/null || true
    exit 0
  fi
  if [ -e "$TURNED" ] && [ "$(cat "$CONSOLE/rotate" 2> /dev/null)" != 2 ]; then
    echo 2 2> /dev/null > "$CONSOLE/rotate_all" || true
  fi
  seconds=$((seconds + 1))
  sleep 1
done
kill "$painter" 2> /dev/null || true
wait "$painter" 2> /dev/null
say "The display did not start. Log in with SSH and run: systemctl status mesh-station-kiosk"
