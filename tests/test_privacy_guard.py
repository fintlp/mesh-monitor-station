"""The privacy check in CI, with the event of a pull request as GitHub sends it."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
GONE = "1" * 40

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


@pytest.fixture
def repo(tmp_path):
    """A repository of its own, so that the test does not depend on the history of this one."""
    folder = tmp_path / "repo"
    folder.mkdir()
    who = ["-c", "user.name=Example", "-c", "user.email=example@example.com", "-c", "commit.gpgsign=false"]
    for command in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "Start"], ["commit", "-q", "--allow-empty", "-m", "Change"]):
        subprocess.run(["git", *who, *command], cwd=folder, check=True)
    return folder


def check(repo, state, body, head=None):
    commit = lambda name: subprocess.run(["git", "rev-parse", name], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()  # noqa: E731
    event = repo.parent / "event.json"
    event.write_text(json.dumps({"action": "edited", "pull_request": {"number": 1, "state": state, "title": "Example", "body": body,
                                                                       "base": {"sha": commit("HEAD~1")}, "head": {"sha": head or commit("HEAD")}}}))
    clean = {k: v for k, v in os.environ.items() if k not in ("GITHUB_TOKEN", "PRIVACY_DENYLIST")}
    return subprocess.run(["node", str(ROOT / "scripts" / "privacy-guard.mjs"), "--ci"], cwd=repo, capture_output=True, text=True, timeout=30,
                          env={**clean, "GITHUB_EVENT_PATH": str(event), "HOME": str(repo.parent)})


def test_the_text_of_a_closed_pull_request_without_its_branch_is_still_checked(repo):
    done = check(repo, "closed", "Nothing private", GONE)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "only its title and text were checked" in done.stdout
    assert check(repo, "closed", "The node is at " + ".".join(["10", "1", "2", "3"]), GONE).returncode == 1


def test_an_open_pull_request_without_its_commits_fails(repo):
    assert check(repo, "open", "Nothing private", GONE).returncode != 0
    assert check(repo, "open", "Nothing private").returncode == 0


def test_the_signature_of_dependabot_is_no_private_address(repo):
    assert check(repo, "open", "Signed-off-by: dependabot[bot] <support@github.com>").returncode == 0
    assert check(repo, "open", "Signed-off-by: Somebody <" + "somebody" + "@github.com>").returncode == 1
