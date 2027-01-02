# Contributing

Please open an issue before a larger change. Every change goes through a pull request with tests.

This repository is public. Use placeholders in code, tests, docs, pull requests and issues: addresses `192.0.2.x`, node ids `!a1b2c3d4`, names such as `Hilltop Router`, email `name@example.com`.

## The three ways stay even

A node reaches the station through OpenClaw, over the network or over USB. A feature works in all three ways. If one way cannot do it, the table [Three ways to get the numbers](docs/USING.md#three-ways-to-get-the-numbers) says "no" or "not yet", and why. Every pull request that adds a feature updates this table. A test checks that each "no" has a reason. It cannot notice a feature that nobody has entered.

## What came over the radio

It may be shown, counted or start a fixed alert, but it never decides what an agent does. A pull request that adds a source, or a new way out of the station, adds its line to [the table](docs/ARCHITECTURE.md#what-came-over-the-radio) and a marker to `tests/test_radio_content.py`. An alert has fixed words and a word from the list of the owner, and nothing else that was heard. No text, name or picture from the air may start an agent, a command or a message.

## Release

For the maintainer. A station installs only signed releases.

1. Once: create the key with `ssh-keygen -t ed25519 -f ~/.ssh/mesh-station-release`, with a passphrase. Put `release ` and the content of the `.pub` file as one line into `station/release-signers`, in a pull request. Keep a copy of the key in a safe place: without it, running stations accept no further update.
2. Set `VERSION`, update `CHANGELOG.md`, merge.
3. Create a **draft** release for the new tag, for example `v2026.12.1`, on `main`.
4. In a clean copy of `main`, run `bash scripts/sign-release.sh`. It stops when a check of this commit on GitHub is missing or has not passed. It signs the file list and adds the signature and the file for a new card (`card/vendor-data`) to the draft.
5. Publish the draft. After that, nothing in the release can be changed.

To replace the key, add the new line to `station/release-signers` and sign that release with the old key. `card/vendor-data` carries the key, too: change it in the first release that is signed with the new one.

After a change in `station/`, `system/`, `install.sh` or the `requirements-*.txt` files, run `python3 scripts/make-manifest.py`. An update runs the installer only if `station/setup-files.txt` has changed.

## JavaScript

ESLint looks for faults in all JavaScript files: names that do not exist, something nobody uses, keys that are there twice, lines that are never reached. It has no rules for how the code looks. It runs on every pull request, and with Node.js on your own computer:

```sh
npm ci --prefix scripts/lint --ignore-scripts
npm run --prefix scripts/lint lint
```

The rules and the names of the browser that the pages may use are in `scripts/lint/eslint.config.mjs`. The versions are fixed in `scripts/lint/package-lock.json`. Nothing of it goes onto a station.

## Click tests

`tests/click` starts the real station with a pretend radio and invented nodes, and a real browser goes through the pages with a mouse, a finger and a keyboard, while new numbers keep coming in. Nothing on your computer is changed. One test presses every key of every page on nine kinds of station, from a new one to one with several nodes and radios, and fails when program code or a missing value is on the display. They run on every pull request, and with Docker on your own computer, in the folder of this repository:

```
docker run --rm --tmpfs /tmp:exec -v "$PWD":/w -w /w python:3.13 bash tests/click/run.sh
```

What follows `run.sh` goes to pytest, for example `-k map`. A failed test leaves a picture in `click-pictures/`. If somebody finds a fault by hand, add a test for it to `test_found_by_hand.py`.

## Privacy guard

The `privacy-guard` workflow checks every pull request and every push to `main`: added lines, commit messages, and the pull request title and body. It fails on real-looking phone numbers, IPv4 addresses outside the documentation ranges, precise coordinates other than the examples above, personal home paths and email addresses. It also checks a private denylist (names, numbers, places) that is stored in the `PRIVACY_DENYLIST` Actions secret and never in the repository. Findings name the file, line and rule, never the matched text.

A line that must keep such a value on purpose can carry the comment `privacy-guard: allow`. Use it rarely.

### Approving a finding

`privacy-guard` is a required check on `main`, so a pull request with a finding cannot be merged until the finding is fixed or approved. Only the maintainer can approve: add the `privacy-approved` label to the pull request. The check runs again and passes only when the label was applied by a login listed in `PRIVACY_APPROVERS` in the workflow. A label added by anyone else does not count.

An approval covers only the commits that were reviewed. Every new push removes the label, and the check fails again until the maintainer adds it again. After the merge, the check on `main` accepts the approval of the merged pull request.

To check a branch on your machine:

```sh
node scripts/privacy-guard.mjs --range origin/main..HEAD
```

## Simulated computer

`bash tests/pi/run.sh` installs the station with `install.sh` in a container that behaves like a new Raspberry Pi: the same Debian, with systemd, the firewall and SSH. It checks the services, the page and the security check, then installs a second time and compares the settings. `bash tests/pi/run.sh update` installs the latest release with a PIN, nodes, history and settings, goes to this version, back, and compares. `bash tests/pi/run.sh radio` adds and removes a pretend radio as the display does it, and takes one from the latest release to this version and back. `bash tests/pi/run.sh adapter` plugs in a pretend radio that is a network adapter, and looks that it never becomes a network of the computer: on its cable, when its program starts again, after a start of the computer, and when its page is removed. `bash tests/pi/run.sh signed` updates as the display does it, with a signature of a key that is made for the test, goes back with **Earlier version**, and stops an update in the middle. All need Docker, on Linux or on a Mac, and run on every pull request that touches the installation. The display draws into the memory, without a screen.

It is no Raspberry Pi: WiFi, touch, USB, brightness and speed need a real one.

## The skill

`skills/mesh-station-connect` is a listing of its own on ClawHub (`@fintlp/mesh-station-connect`) with its own version. Publish only what is merged on `main`. The display names the skill, so publish it before a station release that mentions it for the first time. ClawHub ignored `--name` for version 1.0.0 and shows the slug, so check the display name on the website after publishing. Raise `--version` and describe the change in `--changelog` for each new version.

```bash
SHA=$(git rev-parse HEAD)
clawhub skill publish skills/mesh-station-connect --slug mesh-station-connect --name "Mesh Station Connect" --owner fintlp --version 1.0.0 --changelog "First version: connect a Mesh Monitor Station to OpenClaw by chat, check it, or disconnect it." --categories communication,integrations --topics meshtastic,meshcore,raspberry-pi,ham-radio,radio --source-repo fintlp/mesh-monitor-station --source-commit "$SHA" --source-ref main --source-path skills/mesh-station-connect --dry-run
```

ClawHub allows 5 topics at most. The command replaces the topics that are set on the ClawHub page, so keep both the same.

Read the output, then run it without `--dry-run`. Compare the published files with the commit, and wait for the security scan.
