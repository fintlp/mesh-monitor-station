#!/bin/sh
# The name of the station and a progress bar while the system starts, so that you see it is working.
# It writes everything again and again, because the display and its text can be set up anew in between.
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
  printf '\033[2J\033[%d;%dH%s' $((rows / 2 - 1)) "$(middle "$2")" "$1" > "$SCREEN" 2> /dev/null || true
}

middle() {
  [ "$columns" -gt "$1" ] && echo $(((columns - $1) / 2 + 1)) || echo 1
}

# The system counts what it still has to start: a number from 0 to 1, for example 0.735.
percent() {
  now="$(systemctl show --property=Progress --value 2> /dev/null)" || now=""
  case "$now" in
    1 | 1.*) echo 100 ;;
    0.*)
      now="${now#0.}00"
      now="${now%"${now#??}"}"
      echo "${now#0}"
      ;;
    *) echo 0 ;;
  esac
}

# A thin line of $1 signs, the first $2 of them white. The rest is for the browser, see waiting.py.
bar() {
  line=""
  count=0
  while [ "$count" -lt "$1" ]; do
    [ "$count" -ne "$2" ] || line="$line$(printf '\033[1;30m')"
    line="$line─"
    count=$((count + 1))
  done
  printf '\033[%d;%dH\033[1;37m%s\033[0m' $((rows / 2 + 2)) "$(middle "$1")" "$line" >> "$SCREEN" 2> /dev/null || true
}

text="Mesh Monitor Station"
most=0
seconds=0
while [ "$seconds" -lt "$SECONDS_MAX" ]; do
  systemctl is-active --quiet mesh-station-kiosk.service && exit 0
  if [ -e "$TURNED" ] && [ "$(cat "$CONSOLE/rotate" 2> /dev/null)" != 2 ]; then
    echo 2 2> /dev/null > "$CONSOLE/rotate_all" || true
  fi
  now="$(percent)"
  case "$now" in "" | *[!0-9]*) now=0 ;; esac
  [ "$now" -le "$most" ] || most="$now" # more work can come up, but a bar never goes back
  say "$text" "${#text}"
  bar 30 $((most * 18 / 100))
  seconds=$((seconds + 1))
  sleep 1
done
failed="The display did not start. Log in with SSH and run: systemctl status mesh-station-kiosk"
say "$failed" "${#failed}"
