#!/bin/bash
# Signs the files of a station update. Adds the signature and the file for a new card to the draft release.
# Usage: bash scripts/sign-release.sh        (key: ~/.ssh/mesh-station-release, or set RELEASE_KEY)
set -euo pipefail

cd "$(dirname "$0")/.."
KEY="${RELEASE_KEY:-$HOME/.ssh/mesh-station-release}"
TAG="v$(tr -d '[:space:]' < VERSION)"
REPO="fintlp/mesh-monitor-station"

git fetch -q origin main
if [ -n "$(git status --porcelain)" ] || [ "$(git rev-parse HEAD)" != "$(git rev-parse origin/main)" ]; then
  echo "Run this in a clean copy of main."
  exit 1
fi
if [ "$(gh release view "$TAG" --repo "$REPO" --json isDraft --jq .isDraft)" != "true" ]; then
  echo "$TAG is not a draft release."
  exit 1
fi

# All tests of exactly this commit must have passed on GitHub. When a test ran again, its newest run counts.
CHECKS="$(gh api "repos/$REPO/commits/$(git rev-parse HEAD)/check-runs?per_page=100" --jq '.check_runs[] | [.name, .conclusion // .status] | @tsv')"
# The simulated computer runs only when a commit changes its files, so it may be missing here. If it is there, it must have passed.
for name in test click privacy-guard; do
  if ! grep -qxF "$name"$'\t'success <<< "$CHECKS"; then
    echo "The check $name has not passed for this commit."
    exit 1
  fi
done
if BAD="$(grep -vE $'\t(success|skipped|neutral)$' <<< "$CHECKS")"; then
  printf 'These checks have not passed:\n%s\n' "$BAD"
  exit 1
fi

FOLDER="$(mktemp -d)"
trap 'rm -rf "$FOLDER"' EXIT
python3 scripts/make-manifest.py
git diff --exit-code -- station/MANIFEST station/setup-files.txt
{ echo "$TAG"; cat station/MANIFEST; } > "$FOLDER/message"
ssh-keygen -Y sign -f "$KEY" -n mesh-monitor-station "$FOLDER/message"
ssh-keygen -Y verify -f station/release-signers -I release -n mesh-monitor-station -s "$FOLDER/message.sig" < "$FOLDER/message"
mv "$FOLDER/message.sig" "$FOLDER/MANIFEST.sig"
gh release upload "$TAG" "$FOLDER/MANIFEST.sig" card/vendor-data --repo "$REPO" --clobber
echo "Signed $TAG. Check the draft on GitHub, then publish it."
