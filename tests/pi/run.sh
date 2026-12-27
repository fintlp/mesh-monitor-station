#!/bin/bash
# Installs the station on a computer that is only simulated, and looks if it works, see CONTRIBUTING.md. Needs Docker, nothing else.
set -euo pipefail
cd "$(dirname "$0")/../.."
name="mesh-station-test-$$"
docker build --quiet --tag mesh-station-test tests/pi
trap 'docker rm --force --volumes "$name" > /dev/null' EXIT
# systemd and the firewall need more rights than a usual container has, but not --privileged: this one cannot reach the devices or the settings of your computer's kernel.
docker run --detach --name "$name" --hostname mesh-station --env container=docker --cgroupns private --tmpfs /run --tmpfs /run/lock --tmpfs /tmp:exec \
  --cap-add SYS_ADMIN --cap-add NET_ADMIN --security-opt apparmor=unconfined --security-opt seccomp=unconfined --shm-size 512m \
  --volume "$PWD":/repository:ro mesh-station-test > /dev/null
if ! docker exec "$name" bash /repository/tests/pi/check.sh; then
  echo "== What the services said"
  docker exec "$name" journalctl --no-pager --lines 200 --output short-monotonic || docker logs "$name"
  exit 1
fi
