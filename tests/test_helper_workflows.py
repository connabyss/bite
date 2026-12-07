"""The paid helper bots (referee, auto-fixer, weekly helper) moved to Night Clerk on CH's PC, which runs a local model
for free. The key is left only where a person asks for it: claude.yml (someone with write access types @claude)
and self-check.yml (Bite writing a missing test for a gap it found, Bite's own paid step, capped by --budget)."""

import re
from pathlib import Path

FLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"


def test_claude_code_action_is_pinned_to_a_commit_not_the_tag_object():
    # f9fffe5 is the v1 tag object; GitHub resolves it, but a pin should name the commit itself (v1^{})
    workflows = sorted(FLOWS.glob("*.yml"))
    uses = [line.split("@", 1)[1].split()[0] for w in workflows
            for line in w.read_text(encoding="utf-8").splitlines() if "anthropics/claude-code-action@" in line]
    # The exact commit isn't pinned here, or every Dependabot bump would fail this test (12-07: 1.0.294 did, though
    # Dependabot had pinned the commit, v1.0.294^{} = 8691f69). What must hold: one full commit SHA everywhere, and
    # never the tag object. Dependabot writes the commit; check a hand edit with git ls-remote (the ^{} line).
    assert uses and len(set(uses)) == 1, uses
    assert re.fullmatch(r"[0-9a-f]{40}", uses[0]) and not uses[0].startswith("f9fffe5"), uses[0]


def test_the_paid_helper_bots_moved_to_night_clerk():
    # 12-02, CH: no paid API calls for the helper bots ("more doing what the night clerk does"). The referee, the
    # fixer (now suggestions only) and the weekly idea run in bot/night_clerk.py on the local model.
    for gone in ("bot-referee.yml", "bot-autofix.yml", "weekly-helper.yml"):
        assert not (FLOWS / gone).exists()
    # and their scripts with them, so nothing half-wired is left for someone to start again by mistake
    scripts = FLOWS.parent / "scripts"
    for gone in ("referee_ask.py", "referee_gather.py", "autofix_gather.py", "autofix_reply.py"):
        assert not (scripts / gone).exists(), gone
    assert sorted(w.name for w in FLOWS.glob("*.yml") if "ANTHROPIC_API_KEY" in w.read_text(encoding="utf-8")) == ["claude.yml", "self-check.yml"]
    clerk = (FLOWS.parent.parent / "bot" / "night_clerk.py").read_text(encoding="utf-8")
    assert "def referee(" in clerk and "def idea_all(" in clerk
