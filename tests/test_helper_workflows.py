"""The weekly helper spends the repo's API key, so it must stay capped and quiet."""

from pathlib import Path

FLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"
WEEKLY = (FLOWS / "weekly-helper.yml").read_text(encoding="utf-8")


def test_weekly_helper_is_capped():
    for flow in (WEEKLY,):
        assert "--model sonnet" in flow and "--max-turns" in flow and "--max-budget-usd" in flow
        assert "timeout-minutes:" in flow
        # the key only goes to the action; the run steps only learn whether it is set
        assert flow.count("anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}") == 1
        assert "HAS_KEY: ${{ secrets.ANTHROPIC_API_KEY != '' }}" in flow


def test_weekly_helper_skips_while_its_last_pull_request_is_open():
    assert "--label weekly-helper --state open" in WEEKLY
    assert "open_prs.txt" in WEEKLY and "Do NOT touch any" in WEEKLY


def test_claude_code_action_is_pinned_to_a_commit_not_the_tag_object():
    # f9fffe5 is the v1 tag object; GitHub resolves it, but a pin should name the commit itself (v1^{})
    workflows = sorted(FLOWS.glob("*.yml"))
    uses = [line.split("@", 1)[1].split()[0] for w in workflows
            for line in w.read_text(encoding="utf-8").splitlines() if "anthropics/claude-code-action@" in line]
    assert uses and set(uses) == {"4411a9e9b0283becf4b924f7bce360fd7756c78c"}


def test_the_bot_referee_is_retired():
    # 12-02, CH: no paid API calls for the referee. The free option, GitHub Models, now answers every request
    # with a plain-text "OK" (checked from an Action on 12-02), so the referee is gone; CodeRabbit already reviews.
    assert not (FLOWS / "bot-referee.yml").exists()
    assert not list((FLOWS.parent / "scripts").glob("referee_*.py"))
