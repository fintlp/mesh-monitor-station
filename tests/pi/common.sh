# shellcheck shell=bash
# For the other scripts here, inside the simulated computer: how to look at the station, and what is right.
set -euo pipefail
problems=0

ok() { echo "  ok    $1"; }
bad() { echo "  FAILS $1"; problems=$((problems + 1)); }
check() { local words="$1"; shift; if "$@" > /tmp/said 2>&1; then ok "$words"; else bad "$words"; tail -n 5 /tmp/said; fi; }

answers() { curl --silent --fail --retry 20 --retry-delay 1 --retry-all-errors --output /dev/null http://127.0.0.1:8137/; }
quiet() { [ "$(systemctl show --property NRestarts --value "$1")" = 0 ]; }
settings() { find /etc/mesh-station /etc/sudoers.d /etc/ssh/sshd_config.d /etc/systemd/system -type f -print0 | sort -z | xargs -0 sha256sum; }
# The way of the page: the user of the station asks the root helper through sudo.
ask() { echo "$1" | runuser -u mesh-station -- sudo -n /usr/local/sbin/mesh-station-admin request | tee /dev/stderr | grep -q '"ok": true'; }

pin() { ask "{\"pin\": \"123456\", $1}"; }
version() { basename "$(readlink -f /opt/mesh-station/current)"; }

# A job goes on in a service of its own, and the page asks for its end.
job() {
  pin "$1" || return 1
  for _ in $(seq 900); do
    python3 -c 'import json; done = json.load(open("/var/lib/mesh-station-admin/job.json")); print(done); raise SystemExit(0 if done.get("busy") is False else 1)' 2> /dev/null > /tmp/job && break
    sleep 1
  done
  cat /tmp/job
  grep -q "'ok': True" /tmp/job
}

# One delivery of the gateway, and what the system log says about it. systemd takes ten seconds to tidy up after a login that is a session.
deliver() {
  rm -f /tmp/key /tmp/key.pub
  ssh-keygen -q -t ed25519 -N "" -f /tmp/key
  [ -n "${1:-}" ] || install -m 644 <(echo "restrict $(cat /tmp/key.pub)") /etc/mesh-station/authorized_keys
  journalctl --sync
  journalctl --lines 0 --show-cursor | sed -n 's/^-- cursor: //p' > /tmp/cursor
  echo '{}' | ssh -i /tmp/key -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null mesh-station@127.0.0.1 receive > /tmp/delivered 2>&1 || true
  sleep 15
  journalctl --sync
  journalctl --after-cursor "$(cat /tmp/cursor)" --output short-monotonic --no-pager > /tmp/log
  echo "  $(wc -l < /tmp/log) lines in the system log, $(journalctl --after-cursor "$(cat /tmp/cursor)" --output export --no-pager | wc -c) bytes"
}

look() {
  for unit in mesh-station-server.service mesh-station-direct.service mesh-station-kiosk.service mesh-station-firewall.service mesh-station-update.timer mesh-station-brightness.timer ssh.service; do
    check "$unit runs" systemctl is-active "$unit"
  done
  check "the page answers" answers
  sleep 20  # time for the browser, and for a service that fails again and again
  for unit in mesh-station-server.service mesh-station-direct.service mesh-station-kiosk.service; do check "$unit has not started again" quiet "$unit"; done
  check "the browser runs" pgrep --uid mesh-kiosk --full "type=renderer"
  check "the firewall lets nobody in unasked" sh -c 'nft list table inet mesh_station | grep -q "policy drop"'
  check "SSH takes keys only" sh -c 'sshd -T | grep -qx "passwordauthentication no"'
  check "the installed files are the ones of this version" sh -c "cd /opt/mesh-station/current && sed 's/ /  /' MANIFEST | sha256sum --quiet --check"
  mesh-station-admin security-check > /tmp/security || true
  if grep -q "^FIX" /tmp/security; then bad "the security check has nothing to fix"; cat /tmp/security; else ok "the security check has nothing to fix"; fi
}

timeout 60 sh -c 'until systemctl is-system-running 2> /dev/null | grep -qE "running|degraded"; do sleep 1; done'
echo "== The computer runs: $(. /etc/os-release && echo "$PRETTY_NAME"), $(dpkg --print-architecture)"

cp -r /repository /root/station  # as a download, so nothing gets into the folder of the repository

finish() {
  echo
  if [ "$problems" -gt 0 ]; then echo "$problems checks failed."; exit 1; fi
  echo "All checks passed."
}
