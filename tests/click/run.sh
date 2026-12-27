#!/bin/bash
# Runs the click tests, on GitHub, on a Linux computer or in a container, see CONTRIBUTING.md. What follows the name goes to pytest.
set -euo pipefail
cd "$(dirname "$0")/../.."
tools=$(mktemp -d)
trap 'rm -rf "$tools"' EXIT
python3 -m venv "$tools"
"$tools/bin/pip" install --quiet --disable-pip-version-check --require-hashes --only-binary :all: -r tests/click/requirements.txt
"$tools/bin/playwright" install --with-deps --only-shell chromium
try() { "$tools/bin/pytest" -p no:cacheprovider --tb=short --durations=5 "$@"; }
if [ $# -gt 0 ]; then
  try tests/click "$@"
else
  try tests/click --ignore tests/click/test_every_page.py
  try tests/click/test_every_page.py --numprocesses 4 -rP  # each kind of station has its own, so they can run at the same time
fi
