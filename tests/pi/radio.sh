#!/bin/bash
# Runs inside the simulated computer: an amateur radio on a pretend cable. The display adds and removes it, and an update keeps it, there and back.
source /repository/tests/pi/common.sh
etc=/etc/mesh-station
program=/opt/mesh-station/addons/radio
units=/etc/systemd/system
first=usb-Example_Radio_100001-if00-port0
second=usb-Example_Radio_100002-if00-port0

setup() { echo "== Installing $1"; (cd "/root/$1" && ANY_ARCH=yes bash install.sh) > /tmp/setup 2>&1 || { tail -n 40 /tmp/setup; exit 1; }; answers; }
pin() { ask "{\"pin\": \"123456\", $1}"; }
refuses() { ! pin "$1"; }
version() { basename "$(readlink -f /opt/mesh-station/current)"; }
end() { if [ "$1" != 1 ]; then echo "-$1"; fi; }

# A job goes on in a service of its own, and the page asks for its end.
job() {
  pin "$1" || return 1
  for _ in $(seq 60); do
    python3 -c 'import json; done = json.load(open("/var/lib/mesh-station-admin/job.json")); print(done); raise SystemExit(0 if done.get("busy") is False else 1)' 2> /dev/null > /tmp/job && break
    sleep 1
  done
  cat /tmp/job
  grep -q "'ok': True" /tmp/job
}

runs() {
  local what="mesh-station-radio$(end "$1")"
  check "$what.service runs" systemctl is-active "$what.service"
  check "it starts with the computer" systemctl is-enabled "$what.service"
  check "the radio answers it" timeout 60 sh -c "until grep -Eq '\"state\": *\"ready\"' /run/$what/radio.json; do sleep 1; done"
}
page() { check "the page of radio $1 gets its numbers" sh -c "curl --silent --fail http://127.0.0.1:8137/$2 | grep -q '\"ready\"'"; }

# The program is the one of the version that is installed, and nothing else is left there.
program_of() {
  local name problems=""
  for name in radio radio-aprs radio-pictures radio-settings radio-sound radio-afsk radio-net radio-link radio-ferrite1 radio-rfoundry1 plain usb; do cmp "/root/$1/station/$name.py" "$program/$name.py" || problems=yes; done
  cmp "/root/$1/station/radio.js" $etc/addon/addon.js || problems=yes
  [ "$(find $program -name '*.py' | wc -l)" = 12 ] || { find $program; problems=yes; }
  [ -z "$problems" ]
}

none() {
  local left
  left=$(find $etc $units $program /var/lib/mesh-station-radio* /run/mesh-station-radio* \( -name '*radio*' ! -name '*.service.d' -o -name 'addon.js*' \) 2> /dev/null || true)
  echo "$left"
  [ -z "$left" ]
}

python3 /repository/tests/pi/cable.py $first $second > /tmp/cable 2>&1 &
cable=$!
trap 'kill $cable; cat /tmp/cable' EXIT
timeout 20 sh -c "until test -e /dev/serial/by-id/$second; do sleep 1; done"

echo "== A new station, and the display adds a radio"
setup station
check "nothing of a radio is there" none
check "a PIN" ask '{"action": "pin-first", "pin": "123456"}'
check "the display finds both cables" sh -c "echo '{\"pin\": \"123456\", \"action\": \"usb-list\"}' | runuser -u mesh-station -- sudo -n /usr/local/sbin/mesh-station-admin request | grep $first | grep -q $second"
display=$(systemctl show --property InvocationID --value mesh-station-kiosk.service)
check "without the PIN nothing is added" sh -c "echo '{\"action\": \"radio-add\", \"device\": \"$first\", \"tune\": true}' | runuser -u mesh-station -- sudo -n /usr/local/sbin/mesh-station-admin request | grep -q '\"ok\": false'"
check "a radio to tune" job "\"action\": \"radio-add\", \"device\": \"$first\", \"tune\": true"
cat $etc/radio.json
check "its settings" python3 -c "import json; one = json.load(open('$etc/radio.json')); assert (one['device'], one['tune']) == ('$first', True), one"
runs 1
page 1 addon.json
check "its program is the one of this version" program_of station
check "the same cable is not taken twice" refuses "\"action\": \"radio-add\", \"device\": \"$first\", \"tune\": true"
check "a second radio, only to show" job "\"action\": \"radio-add\", \"device\": \"$second\", \"tune\": false"
check "its settings" python3 -c "import json; one = json.load(open('$etc/radio-2.json')); assert (one['device'], one['tune']) == ('$second', False), one"
runs 2
page 2 addons/radio-2/addon.json
check "the first radio may no longer be tuned" pin '"action": "radio-set", "radio": 1, "tune": false'
check "that is stored" grep -q '"tune": false' $etc/radio.json
runs 1
look
echo "== The display removes both"
check "the second radio goes" job '"action": "radio-remove", "radio": 2'
runs 1
check "the first radio goes" job '"action": "radio-remove", "radio": 1'
check "nothing of a radio is left" none
check "the display was not restarted for all this" [ "$display" = "$(systemctl show --property InvocationID --value mesh-station-kiosk.service)" ]
check "a radio that is gone cannot be removed" refuses '"action": "radio-remove", "radio": 1'

for words in "" show; do
  echo "== A radio at the earlier version, added with its script: ${words:-to tune}"
  setup earlier
  # shellcheck disable=SC2086
  check "the script of the earlier version" bash /root/earlier/addons/radio/install.sh $first $words
  runs 1
  cp $etc/radio.json /tmp/radio-before
  cat $etc/radio.json
  old=$(version)

  setup station
  check "the settings of the radio are as before" diff /tmp/radio-before $etc/radio.json
  check "its program is the one of the new version" program_of station
  runs 1
  page 1 addon.json
  look

  if [ "$old" != "$(version)" ]; then
    echo "== Back with the key Earlier version"
    echo "$old" > /opt/mesh-station/previous  # an update from the display writes this
    check "back to $old" job '"action": "station-rollback"'
    check "it is $old" [ "$(version)" = "$old" ]
    runs 1
    page 1 addon.json
    check "the settings of the radio are as before" diff /tmp/radio-before $etc/radio.json
  fi

  echo "== Back with the installer, and forward again"
  setup earlier
  runs 1
  page 1 addon.json
  setup station
  check "the settings of the radio are as before" diff /tmp/radio-before $etc/radio.json
  check "its program is the one of the new version" program_of station
  runs 1
  check "the radio goes" job '"action": "radio-remove", "radio": 1'
  check "nothing of a radio is left" none
done
finish
