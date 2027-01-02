#!/bin/bash
# Installs the station on a computer that is only simulated, and looks if it works, see CONTRIBUTING.md. Needs Docker and git.
#   bash tests/pi/run.sh            a new station, and the installer once more
#   bash tests/pi/run.sh update     from the latest release to this version with all settings, and back
#   bash tests/pi/run.sh radio      the display adds and removes a pretend radio, and an update keeps it, there and back
#   bash tests/pi/run.sh adapter    a pretend radio that is a network adapter on USB, and it never becomes a network of the computer
#   bash tests/pi/run.sh signed     updates from the display with a signature, the key Earlier version, and a stop in the middle
# EARLIER=COMMIT in front takes another version than the latest release.
set -euo pipefail
cd "$(dirname "$0")/../.."
what="${1:-install}"
case "$what" in install | update | radio | adapter | signed) ;; *) echo "Usage: bash tests/pi/run.sh [update | radio | adapter | signed]"; exit 1 ;; esac
name="mesh-station-test-$$"
earlier="${EARLIER:-}"
[ -n "$earlier" ] || earlier=$(git tag --sort=-version:refname | grep -m 1 '^v') || earlier=""
if [[ "$what" =~ ^(update|radio|signed)$ ]] && [ -z "$earlier" ]; then echo "No release is known here. Run: git fetch --tags"; exit 1; fi
docker build --quiet --tag mesh-station-test tests/pi
trap 'docker rm --force --volumes "$name" > /dev/null' EXIT
# systemd and the firewall need more rights than a usual container has, but not --privileged: this one cannot reach the devices or the settings of your computer's kernel.
docker run --detach --name "$name" --hostname mesh-station --env container=docker --cgroupns private --tmpfs /run --tmpfs /run/lock --tmpfs /tmp:exec \
  --cap-add SYS_ADMIN --cap-add NET_ADMIN --security-opt apparmor=unconfined --security-opt seccomp=unconfined --shm-size 512m \
  --volume "$PWD":/repository:ro mesh-station-test > /dev/null
if [[ "$what" =~ ^(update|radio|signed)$ ]]; then
  echo "== The earlier version is $earlier"
  git archive --prefix=earlier/ "$earlier" | docker exec --interactive "$name" tar --extract --directory /root
fi
run() { docker exec "$name" bash "/repository/tests/pi/$what.sh" "$@"; }
# The adapter needs a start of the computer, too.
again() { if [ "$what" = adapter ]; then docker restart "$name" > /dev/null && run again; fi; }
if ! { run && again; }; then
  echo "== What the services said"
  docker exec "$name" journalctl --no-pager --lines 200 --output short-monotonic || docker logs "$name"
  exit 1
fi
