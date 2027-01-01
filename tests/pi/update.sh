#!/bin/bash
# Runs inside the simulated computer: the latest release with settings, then this version, back again, and the same for a station that gets its numbers through OpenClaw.
source /repository/tests/pi/common.sh
etc=/etc/mesh-station
data=/var/lib/mesh-station

setup() { echo "== Installing $1"; (cd "/root/$1" && ANY_ARCH=yes bash install.sh) > /tmp/setup 2>&1 || { tail -n 40 /tmp/setup; exit 1; }; answers; }
# The content, the owner and the rights of every file with a setting. What the station has found out itself is not one.
files() { find "$etc" -maxdepth 1 -name '*.json' ! -name updates-found.json -print0 | sort -z | xargs -0 -I {} sh -c 'echo "$(stat --format "%U %G %a %n" "$1") $(sha256sum < "$1")"' - {}; }
seen() { python3 /repository/tests/pi/seen.py "$@"; }
pin() { ask "{\"pin\": \"123456\", $1}"; }

same() {
  files > /tmp/files-now
  check "every settings file is as before" diff /tmp/files-before /tmp/files-now
  check "the old PIN works" pin '"action": "info"'
  check "a wrong PIN does not" sh -c '! echo "{\"pin\": \"999999\", \"action\": \"info\"}" | runuser -u mesh-station -- sudo -n /usr/local/sbin/mesh-station-admin request | grep -q "\"ok\": true"'
  check "the same nodes, numbers, history and switches are there" seen compare
}
remember() { files > /tmp/files-before; seen remember; }

second() { ! test -e $etc/more-sources.json || check "the page shows the second node" timeout 60 sh -c 'until curl --silent --fail http://127.0.0.1:8137/data.json | grep -q "\"meshtastic-2\""; do sleep 1; done'; }

setup earlier
check "a PIN" ask '{"action": "pin-first", "pin": "123456"}'
# Nobody listens there. The station shows the nodes all the same, with their history.
seen history
check "a Meshtastic node" pin '"action": "source-set", "mesh": "meshtastic", "mode": "direct", "host": "127.0.0.1", "port": 9'
check "a MeshCore node" pin '"action": "source-set", "mesh": "meshcore", "mode": "direct", "host": "127.0.0.1", "port": 10'
check "the dark display" pin '"action": "show-set", "look": "dark"'
check "the map" pin '"action": "show-set", "map": true'
check "one number less" pin '"action": "show-set", "mesh": "meshcore", "part": "noise", "on": false'
echo '{"meshtastic": ["0:LongFast"], "meshcore": []}' > $etc/ticker.json
chmod 644 $etc/ticker.json
remember
cat $etc/sources.json; echo

setup station
look
same
check "no file for more nodes" test ! -e $etc/more-sources.json
check "no radio has appeared" sh -c '[ -z "$(ls -d /etc/systemd/system/mesh-station-radio* /opt/mesh-station/addons/radio /etc/mesh-station/radio* 2> /dev/null)" ]'

if grep -q '"source-add"' /root/station/station/admin.py; then
  check "a second Meshtastic node" pin '"action": "source-add", "mesh": "meshtastic", "mode": "direct", "host": "127.0.0.1", "port": 11'
  check "it has a file of its own" grep -q '"meshtastic-2"' $etc/more-sources.json
  second
  files > /tmp/files-before
fi

setup earlier
for unit in mesh-station-server.service mesh-station-direct.service; do check "$unit runs" systemctl is-active "$unit"; done
same

setup station
same
second

echo "== The same through OpenClaw"
rm -f $etc/more-sources.json
echo '{"name": "Example computer", "since": "2026-12-01T12:00:00+00:00"}' > $etc/binding.json
chmod 644 $etc/binding.json
setup earlier
for mesh in meshtastic meshcore; do check "$mesh through OpenClaw" pin "\"action\": \"source-set\", \"mesh\": \"$mesh\", \"mode\": \"gateway\""; done
seen gateway
echo "== A delivery with the earlier version"
deliver
cat /tmp/log
remember
cat $etc/sources.json; echo
setup station
look
same
finish
