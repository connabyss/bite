"""The bot referee and the weekly helper spend the repo's API key, so they must stay capped and quiet."""

from pathlib import Path

FLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"
REFEREE = (FLOWS / "bot-referee.yml").read_text(encoding="utf-8")
WEEKLY = (FLOWS / "weekly-helper.yml").read_text(encoding="utf-8")


def test_both_are_capped():
    for flow in (REFEREE, WEEKLY):
        assert "--model sonnet" in flow and "--max-turns" in flow and "--max-budget-usd" in flow
        assert "timeout-minutes:" in flow
        # the key only goes to the action; the run steps only learn whether it is set
        assert flow.count("anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}") == 1
        assert "HAS_KEY: ${{ secrets.ANTHROPIC_API_KEY != '' }}" in flow


def test_referee_runs_trusted_code_and_cannot_run_commands():
    assert "ref: ${{ github.event.repository.default_branch }}" in REFEREE
    assert "--disallowedTools Bash" in REFEREE
    # it never answers itself or the other Claude workflow, and only one waits per pull request
    assert "!= 'github-actions[bot]'" in REFEREE and "!= 'claude[bot]'" in REFEREE
    assert "cancel-in-progress: true" in REFEREE


def test_weekly_helper_skips_while_its_last_pull_request_is_open():
    assert "--label weekly-helper --state open" in WEEKLY
    assert "open_prs.txt" in WEEKLY and "Do NOT touch any" in WEEKLY


def test_referee_accepts_the_review_bots_that_wake_it():
    # it only ever starts from a bot's review or comment, and claude-code-action refuses bot-started runs
    # unless they are allowed (past-forever #53: "Workflow initiated by non-human actor: coderabbitai")
    assert 'allowed_bots: "*"' in REFEREE
    # its job name must not clash with past-forever's test job "referee"
    assert "\n  bot-referee:\n" in REFEREE


def test_referee_does_not_weigh_the_auto_fixer():
    gather = (FLOWS.parent / "scripts" / "referee_gather.py").read_text(encoding="utf-8")
    assert '"<!-- bot-autofix -->"' in gather and "AUTOFIX not in" in gather
