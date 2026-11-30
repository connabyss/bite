"""Dependabot's grouped minor and patch updates get auto-merge switched on; major updates never do (2026-11-27).
Bite #270 sat open and green because the repo allowed auto-merge but nothing turned it on. No key, no network."""
import re
from pathlib import Path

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
    assert 'if [ "$state" = "$HEAD_SHA true" ]; then' in stop
