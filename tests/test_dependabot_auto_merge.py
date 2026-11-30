"""Dependabot's grouped minor and patch updates get auto-merge switched on; major updates never do (2026-11-27).
Bite #270 sat open and green because the repo allowed auto-merge but nothing turned it on. No key, no network."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parent.parent
FLOW = (KIT / ".github" / "workflows" / "dependabot-auto-merge.yml").read_text(encoding="utf-8")
DEPENDABOT = (KIT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
PATTERN = re.search(r'\[\[ "\$BRANCH" =~ (\S+) \]\]', FLOW).group(1)


def auto_merges(branch):
    return re.fullmatch(PATTERN.lstrip("^").rstrip("$"), branch) is not None


def test_it_switches_on_auto_merge_and_never_merges_or_runs_code_itself():
    assert "gh pr merge --auto --squash" in FLOW
    assert "uses:" not in FLOW
    assert "dependabot[bot]" in FLOW


def test_minor_and_patch_groups_are_auto_merged():
    assert auto_merges("dependabot/github_actions/actions-c2ef8f4caa")  # the branch of #270
    assert auto_merges("dependabot/pip/python-0a1b2c3d4e")


def test_major_groups_and_single_updates_wait_for_a_person():
    assert not auto_merges("dependabot/github_actions/actions-major-c2ef8f4caa")
    assert not auto_merges("dependabot/pip/python-major-0a1b2c3d4e")
    assert not auto_merges("dependabot/pip/requests-3.0.0")  # e.g. an ungrouped security update


def test_the_group_names_match_dependabot_yml():
    for group in ("actions:", "python:", "actions-major:", "python-major:"):
        assert f"\n      {group}" in DEPENDABOT


def test_only_pull_requests_into_main_pushed_by_dependabot_itself():
    # CodeRabbit on trawl#63: a Dependabot PR into another branch, or a push by someone else, must not qualify
    gate = FLOW.split("if: >-", 1)[1].split("runs-on:", 1)[0]
    assert "github.event.pull_request.base.ref == 'main'" in gate
    assert "github.actor == 'dependabot[bot]'" in gate


def test_the_merge_is_pinned_to_the_commit_dependabot_pushed():
    # CodeRabbit on bite#286: a queued run must not switch auto-merge on for a later push by someone else, and a
    # reopen (whose actor is the person reopening) isn't a push at all
    assert 'gh pr merge --auto --squash --match-head-commit "$HEAD_SHA" "$PR_URL"' in FLOW
    assert "HEAD_SHA: ${{ github.event.pull_request.head.sha }}" in FLOW
    assert "types: [opened, synchronize]" in FLOW
    assert 'if [ "$now" != "$HEAD_SHA main" ]; then' in FLOW  # and rechecks head and base before it


def test_a_push_by_someone_else_switches_auto_merge_back_off():
    # CodeRabbit on past-forever#67: skipping the job alone leaves auto-merge on from Dependabot's earlier push
    stop = FLOW.split("stop-auto-merge:", 1)[1]
    assert "github.event.action == 'synchronize'" in stop
    assert "github.actor != 'dependabot[bot]'" in stop
    assert 'gh pr merge --disable-auto "$PR_URL"' in stop
    # CodeRabbit on past-forever#67, round 2: runs go one at a time per PR, and a stop only acts on its own push
    assert "group: dependabot-auto-merge-${{ github.event.pull_request.number }}" in FLOW
    assert "cancel-in-progress: false" in FLOW
    assert "queue: max" in FLOW  # a waiting stop run is never replaced by a newer pending run
    assert 'if [ "$state" = "$HEAD_SHA true" ]; then' in stop


BRANCH_THAT_QUALIFIES = "dependabot/github_actions/actions-dd39455b1f"


def _step(job):
    # the shell script of one job's single `run: |` step, as bash will see it
    section = FLOW.split(f"\n  {job}:\n", 1)[1].split("\n  stop-auto-merge:\n", 1)[0]
    lines = section.split("      - run: |\n", 1)[1].splitlines()
    return "\n".join(line[10:] for line in lines) + "\n"


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="runs the step with bash")
@pytest.mark.parametrize("job", ["auto-merge", "stop-auto-merge"])
def test_a_failed_gh_api_call_fails_the_job(job, tmp_path):
    # CodeRabbit on bite#286: `if [ "$(gh api ...)" = true ]` hides a failed lookup (set -e doesn't reach inside the
    # test), so the stop job passed as "already off". Each lookup must fail the job and touch nothing.
    log = tmp_path / "gh.log"
    fake = tmp_path / "gh"
    fake.write_text('#!/bin/sh\necho "$*" >> "$GH_LOG"\n[ "$1" = api ] && exit 1\nexit 0\n', encoding="utf-8")
    fake.chmod(0o755)
    env = dict(os.environ, PATH=f"{tmp_path}{os.pathsep}{os.environ['PATH']}", GH_LOG=str(log), HEAD_SHA="abc123",
               PR_API="https://api.github.com/repos/o/r/pulls/1", PR_URL="https://github.com/o/r/pull/1",
               BRANCH=BRANCH_THAT_QUALIFIES)
    done = subprocess.run(["bash", "-c", _step(job)], env=env, capture_output=True, text=True)
    calls = log.read_text(encoding="utf-8") if log.exists() else ""
    assert done.returncode != 0, done.stdout + done.stderr
    assert calls.startswith("api "), calls
    assert "pr merge" not in calls, calls
