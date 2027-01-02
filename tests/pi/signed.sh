#!/bin/bash
# Runs inside the simulated computer: updates as the display does them, signed with a key that is made here, the key Earlier version, and a stop in the middle.
source /repository/tests/pi/common.sh
offers=/root/offers
first=v2098.1.1
second=v2098.1.2
previous() { [ "$(python3 -B -c 'import importlib.util as u; s = u.spec_from_file_location("admin", "/opt/mesh-station/current/admin.py"); m = u.module_from_spec(s); s.loader.exec_module(m); print(m.earlier())' | tee /dev/stderr)" = "$1" ]; }
is() { [ "$(version)" = "$1" ]; }
refused() { ! job '"action": "station-update"' && grep -q "is not valid" /tmp/job; }
marked() { cmp "/opt/mesh-station/releases/$1/setup-files.txt" /etc/mesh-station/setup-files.txt; }
no_leftovers() { local left; left=$(find /etc /usr/local -name '*.new'; find /opt/mesh-station -maxdepth 3 \( -name '*.new' -o -name '*.old' -o -name '.v20*' \) -not -path '*/venv/*'); echo "$left"; [ -z "$left" ]; }
# A copy of a version that trusts the key of this test, under another number.
make() {
  cp -r "/root/$1" "$2"
  echo "release $(cat /tmp/release-key.pub)" > "$2/station/release-signers"
  [ -z "${3:-}" ] || echo "${3#v}" > "$2/VERSION"
  [ -z "${4:-}" ] || echo "# $4" >> "$2/system/sysctl.conf"
  python3 "$2/scripts/make-manifest.py"
}
offer() {
  make station "$offers/$1" "$1" "${2:-}"
  { echo "$1"; cat "$offers/$1/station/MANIFEST"; } > /tmp/message
  ssh-keygen -q -Y sign -f /tmp/release-key -n mesh-monitor-station /tmp/message
  mv /tmp/message.sig "$offers/$1/MANIFEST.sig"
  echo "$1" > "$offers/latest"
}

mkdir $offers
ssh-keygen -q -t ed25519 -N "" -f /tmp/release-key
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 2 -subj "/CN=Example" -addext "subjectAltName=DNS:api.github.com,DNS:github.com,DNS:raw.githubusercontent.com" \
  -keyout /tmp/web.key -out /usr/local/share/ca-certificates/example.crt 2> /dev/null
update-ca-certificates > /dev/null
echo "127.0.0.1 api.github.com github.com raw.githubusercontent.com" >> /etc/hosts
python3 /repository/tests/pi/release.py $offers /usr/local/share/ca-certificates/example.crt /tmp/web.key > /tmp/web 2>&1 &
web=$!
trap 'kill $web' EXIT

echo "== Installing the earlier version"
make earlier /root/before
(cd /root/before && ANY_ARCH=yes bash install.sh) > /tmp/setup 2>&1 || { tail -n 40 /tmp/setup; exit 1; }
old=$(version)
check "a PIN" ask '{"action": "pin-first", "pin": "123456"}'

echo "== From $old to this version"
offer $first
check "the update" job '"action": "station-update"'
check "it is $first" is $first
check "the system files are of it" marked $first
check "the way back is $old" previous "$old"
check "nothing half done is left" no_leftovers
look

echo "== Earlier version, and the update once more"
check "back" job '"action": "station-rollback"'
check "it is $old" is "$old"
check "the page answers" answers
check "the update" job '"action": "station-update"'
check "it is $first" is $first

echo "== A wrong signature"
offer $second "another system file"
cp $offers/$second/MANIFEST.sig /tmp/good.sig
cp $offers/$first/MANIFEST.sig $offers/$second/MANIFEST.sig
check "is refused" refused
check "it is still $first" is $first
cp /tmp/good.sig $offers/$second/MANIFEST.sig

echo "== An update that stops in the middle"
check "it starts" pin '"action": "station-update"'
check "the new version is in its place" timeout 900 sh -c "until [ \"\$(readlink /opt/mesh-station/current)\" = /opt/mesh-station/releases/$second ]; do sleep 0.1; done"
systemctl kill --signal=KILL mesh-station-job.service
sleep 2
check "the installer was not done" sh -c '! test -e /etc/mesh-station/setup-files.txt'
systemctl restart mesh-station-server.service mesh-station-direct.service
check "the page answers all the same" answers
check "the way back is $first" previous $first
check "the same update once more" job '"action": "station-update"'
check "it is $second" is $second
check "the system files are of it" marked $second
check "the way back is still $first" previous $first
check "nothing half done is left" no_leftovers
look
check "back" job '"action": "station-rollback"'
check "it is $first" is $first
check "the system files are of it" marked $first
look
finish
