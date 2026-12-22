# Contributing

Please open an issue before a larger change. Every change goes through a pull request with tests.

This repository is public. Use placeholders in code, tests, docs, pull requests and issues: addresses `192.0.2.x`, node ids `!a1b2c3d4`, names such as `Hilltop Router`, email `name@example.com`.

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
