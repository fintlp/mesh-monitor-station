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
