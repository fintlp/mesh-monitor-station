#!/bin/bash
# Runs the click tests, on GitHub, on a Linux computer or in a container, see CONTRIBUTING.md. What follows the name goes to pytest.
set -euo pipefail
cd "$(dirname "$0")/../.."
tools=$(mktemp -d)
trap 'rm -rf "$tools"' EXIT
python3 -m venv "$tools"
"$tools/bin/pip" install --quiet --disable-pip-version-check --require-hashes --only-binary :all: -r tests/click/requirements.txt
"$tools/bin/playwright" install --with-deps --only-shell chromium
# Side by side, and each one takes the next test when it is ready, because some take minutes. With words of your own, one after the other.
[ $# -gt 0 ] || set -- --numprocesses 4 --maxschedchunk 1 -rP
"$tools/bin/pytest" -p no:cacheprovider --tb=short --durations=5 tests/click "$@"
