#!/bin/bash
# Runs the click tests, on GitHub, on a Linux computer or in a container, see CONTRIBUTING.md. What follows the name goes to pytest.
set -euo pipefail
cd "$(dirname "$0")/../.."
tools=$(mktemp -d)
trap 'rm -rf "$tools"' EXIT
python3 -m venv "$tools"
"$tools/bin/pip" install --quiet --disable-pip-version-check --require-hashes --only-binary :all: -r tests/click/requirements.txt
"$tools/bin/playwright" install --with-deps --only-shell chromium
"$tools/bin/pytest" -p no:cacheprovider tests/click --tb=short --durations=5 "$@"
