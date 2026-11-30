"""The bot referee and the weekly helper spend the repo's API key, so they must stay capped and quiet."""

import importlib.util
import types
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
    # only named review bots wake it, never github-actions (Bite, itself) or claude[bot]
    gate = REFEREE.split("    if: |", 1)[1].split("runs-on:", 1)[0]
    assert gate.count('fromJSON(\'["coderabbitai[bot]","copilot-pull-request-reviewer[bot]","Copilot"]\')') == 2
    assert "github-actions" not in gate and "claude[bot]" not in gate and "endsWith" not in gate
    assert "cancel-in-progress: true" in REFEREE


def test_weekly_helper_skips_while_its_last_pull_request_is_open():
    assert "--label weekly-helper --state open" in WEEKLY
    assert "open_prs.txt" in WEEKLY and "Do NOT touch any" in WEEKLY


def test_referee_accepts_the_review_bots_that_wake_it():
    # it only ever starts from a bot's review or comment, and claude-code-action refuses bot-started runs
    # unless they are allowed (past-forever #53: "Workflow initiated by non-human actor: coderabbitai")
    # a Copilot review runs as the actor `Copilot`, which the action normalizes to `copilot`
    assert 'allowed_bots: "coderabbitai,copilot-pull-request-reviewer,copilot"' in REFEREE
    # its job name must not clash with past-forever's test job "referee"
    assert "\n  bot-referee:\n" in REFEREE
    # its concurrency lives on the filtered job: a human's comment (skipped job) must not cancel a bot's run
    assert REFEREE.index("concurrency:") > REFEREE.index("\n  bot-referee:\n")


def test_claude_code_action_is_pinned_to_a_commit_not_the_tag_object():
    # f9fffe5 is the v1 tag object; GitHub resolves it, but a pin should name the commit itself (v1^{})
    workflows = sorted(FLOWS.glob("*.yml"))
    uses = [line.split("@", 1)[1].split()[0] for w in workflows
            for line in w.read_text(encoding="utf-8").splitlines() if "anthropics/claude-code-action@" in line]
    assert uses and set(uses) == {"4411a9e9b0283becf4b924f7bce360fd7756c78c"}


def _gather(monkeypatch, tmp_path, talk):
    """Run referee_gather.main() offline on one CodeRabbit review that asks for a change plus `talk`."""
    monkeypatch.setenv("REPO", "o/r")
    monkeypatch.setenv("PR", "1")
    out = tmp_path / "out.txt"
    out.unlink(missing_ok=True)  # the script appends to $GITHUB_OUTPUT
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    spec = importlib.util.spec_from_file_location("referee_gather", FLOWS.parent / "scripts" / "referee_gather.py")
    gather = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gather)
    bot = {"login": "coderabbitai[bot]", "type": "Bot"}
    data = {"reviews": [{"user": bot, "state": "COMMENTED", "submitted_at": "2026-01-01T00:00:00Z",
                         "body": "**Actionable comments posted: 1**"}], "comments": [], "issues": talk}
    monkeypatch.setattr(gather, "api", lambda path: data["issues" if "/issues/" in path else path.rsplit("/", 1)[1]])
    monkeypatch.setattr(gather, "OUT", tmp_path / "referee")
    monkeypatch.setattr(gather.subprocess, "run", lambda *a, **k: types.SimpleNamespace(stdout="diff"))
    gather.main()
    return out.read_text(encoding="utf-8").splitlines()[0]


def test_referee_does_not_weigh_the_auto_fixer(monkeypatch, tmp_path):
    actions = {"login": "github-actions[bot]", "type": "Bot"}
    def said(body):
        return [{"user": actions, "updated_at": "2026-01-01T00:01:00Z", "body": body}]
    # Bite speaking makes two voices with an ask, so the referee runs
    assert _gather(monkeypatch, tmp_path, said("<!-- bite-check --> Bite: ok")) == "run=true"
    # the auto-fixer's (or the referee's own) comment is not a second voice
    assert _gather(monkeypatch, tmp_path, said("<!-- bot-autofix --> fixed it")) == "run=false"
    assert _gather(monkeypatch, tmp_path, said("<!-- bot-referee --> verdict")) == "run=false"
    # a bot that only quotes a marker is still a voice
    assert _gather(monkeypatch, tmp_path, said("Bite: is `<!-- bot-autofix -->` safe here?")) == "run=true"


def test_referee_counts_a_remark_that_lands_while_the_verdict_is_written(monkeypatch, tmp_path):
    actions = {"login": "github-actions[bot]", "type": "Bot"}
    bite = {"user": actions, "updated_at": "2026-01-01T00:02:00Z", "body": "<!-- bite-check --> Bite: ok"}
    # the verdict weighed remarks up to 00:01 but was written at 00:03, after Bite spoke at 00:02
    verdict = {"user": actions, "updated_at": "2026-01-01T00:03:00Z",
               "body": "<!-- bot-referee -->\n<!-- referee-seen: 2026-01-01T00:01:00Z -->\nverdict"}
    assert _gather(monkeypatch, tmp_path, [bite, verdict]) == "run=true"
    # an older verdict without the note falls back to its edit time
    verdict["body"] = "<!-- bot-referee -->\nverdict"
    assert _gather(monkeypatch, tmp_path, [bite, verdict]) == "run=false"
    # a copy of the marker posted by someone else is not the referee's verdict
    verdict["user"] = {"login": "someone", "type": "User"}
    assert _gather(monkeypatch, tmp_path, [bite, verdict]) == "run=true"
    flow = (FLOWS / "bot-referee.yml").read_text(encoding="utf-8")
    assert "<!-- referee-seen: $SEEN -->" in flow and "SEEN: ${{ steps.gather.outputs.seen }}" in flow
    assert 'select(.user.login == "github-actions[bot]" and (.body | startswith("<!-- bot-referee -->")))' in flow


def test_referee_without_a_verdict_warns_instead_of_failing():
    # 11-30, past-forever run 46483672938: Claude ended without writing referee/verdict.md, the job failed and
    # sent a failure alert for a pull request that was fine. A skipped round is a warning, not a red X.
    post = REFEREE[REFEREE.index("- name: post or update the one verdict comment"):]
    no_verdict = next(line for line in post.splitlines() if "[ -s referee/verdict.md ]" in line)
    assert "exit 0" in no_verdict and "exit 1" not in no_verdict and "::warning::" in no_verdict
    assert "Always finish by saving referee/verdict.md with the Write tool" in REFEREE
