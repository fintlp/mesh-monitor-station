#!/bin/bash
# Runs inside the simulated computer: installs the station, looks at it, and installs it once more.
source /repository/tests/pi/common.sh
cd /root/station

# An AI app at the address of this computer in its network, and not at 127.0.0.1.
app() { curl --silent --write-out '\n%{http_code}\n' "$@" "http://$(hostname -I | cut -d ' ' -f 1):8139/mcp"; }
# The station writes its numbers every ten seconds. Before the first time, the answer is "try again in a minute".
asks() {
  local _
  for _ in $(seq 30); do
    app --max-time 5 --header "Authorization: Bearer $1" \
      --data '{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "station_status", "arguments": {}}}' | tee /dev/stderr | grep -q stationVersion && return
    sleep 1
  done
  return 1
}
wrong_key() { app --header "Authorization: Bearer WRONG" --data '{}' | grep -qx 401; }
closed() { ! app --max-time 5; }
own_user() { local user; user=$(ps -o user= -p "$(systemctl show --property MainPID --value mesh-station-apps.service)"); echo "$user"; [ -n "$user" ] && [ "$user" != root ] && [ "$user" != mesh-station ]; }

echo "== First installation"
ANY_ARCH=yes bash install.sh
echo "== Does it work?"
look
check "a PIN can be set at the display" ask '{"action": "pin-first", "pin": "123456"}'
check "the calm start is in the options of the computer" grep -q "quiet" /boot/firmware/cmdline.txt

echo "== An AI app in the home network"
check "nothing listens before somebody switches it on" closed
check "the display switches it on" ask '{"action": "apps-set", "on": true, "pin": "123456"}'
key=$(echo '{"action": "apps-add", "pin": "123456"}' | runuser -u mesh-station -- sudo -n /usr/local/sbin/mesh-station-admin request | python3 -c 'import json, sys; print(json.load(sys.stdin)["key"])')
check "the station answers with the key" asks "$key"
check "a wrong key gets nothing" wrong_key
check "the program runs as a user of its own" own_user

echo "== The system log"
check "it has more room" sh -c 'systemd-analyze cat-config systemd/journald.conf | grep "^RuntimeMaxUse" | tail -n 1 | grep -qx "RuntimeMaxUse=48M"'
check "its service runs" systemctl is-active systemd-journald.service
deliver
cat /tmp/log
check "a login of the gateway is in it" grep -q "Accepted publickey for mesh-station" /tmp/log
check "with few lines" sh -c '[ "$(wc -l < /tmp/log)" -le 25 ]'
check "and without a set of services for it" sh -c '! grep -q "user@" /tmp/log'
deliver wrong-key
check "a failed login is in it" grep -q "authenticating user mesh-station" /tmp/log
rm /etc/mesh-station/authorized_keys

echo "== Second installation"
settings > /tmp/before
ANY_ARCH=yes bash install.sh
echo "== Does it still work?"
look
settings > /tmp/after
check "the PIN and all settings are as before" diff /tmp/before /tmp/after
check "the AI app gets its answers as before" asks "$key"
check "the display switches it off" ask '{"action": "apps-set", "on": false, "pin": "123456"}'
check "then nothing listens" closed
check "and what it could read is gone" timeout 30 sh -c 'while [ -e /run/mesh-station-view/view.json ]; do sleep 1; done'
finish
