"""The weekly helper spends the repo's API key, so it must stay capped; the bot referee must stay free and quiet."""

import importlib.util
import types
from pathlib import Path

FLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"
REFEREE = (FLOWS / "bot-referee.yml").read_text(encoding="utf-8")
WEEKLY = (FLOWS / "weekly-helper.yml").read_text(encoding="utf-8")
_spec = importlib.util.spec_from_file_location("referee_ask", FLOWS.parent / "scripts" / "referee_ask.py")
ASK = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ASK)


def test_weekly_helper_is_capped():
    for flow in (WEEKLY,):
        assert "--model sonnet" in flow and "--max-turns" in flow and "--max-budget-usd" in flow
        assert "timeout-minutes:" in flow
        # the key only goes to the action; the run steps only learn whether it is set
        assert flow.count("anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}") == 1
        assert "HAS_KEY: ${{ secrets.ANTHROPIC_API_KEY != '' }}" in flow


def test_referee_is_free_no_api_key_and_no_agent():
    # 12-02, CH: the referee must not make paid API calls. It asks GitHub Models with the workflow's own token.
    assert "ANTHROPIC" not in REFEREE and "claude-code-action" not in REFEREE and "id-token" not in REFEREE
    assert "models: read" in REFEREE and "python3 .github/scripts/referee_ask.py" in REFEREE
    assert ASK.URL == "https://models.github.ai/inference/chat/completions"


def test_referee_runs_trusted_code_and_cannot_run_commands():
    assert "ref: ${{ github.event.repository.default_branch }}" in REFEREE
    # the model only returns text: no tools, nothing it says is run
    assert '"tools"' not in (FLOWS.parent / "scripts" / "referee_ask.py").read_text(encoding="utf-8")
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
    # it only ever starts from a bot's review or comment (the job's `if` names them, see above)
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
    assert "::warning::" in (FLOWS.parent / "scripts" / "referee_ask.py").read_text(encoding="utf-8")


class _Reply:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.body


def _ask(monkeypatch, tmp_path, opener, bots="### Review by coderabbitai\n\nfix the None crash", diff="+x = 1\n"):
    out = tmp_path / "referee"
    out.mkdir()
    (out / "bots.md").write_text(bots, encoding="utf-8")
    (out / "diff.patch").write_text(diff, encoding="utf-8")
    monkeypatch.setattr(ASK, "OUT", out)
    monkeypatch.setenv("GITHUB_TOKEN", "t0ken")
    monkeypatch.setenv("PR", "7")
    return ASK.main(opener), out


def test_referee_asks_github_models_and_writes_the_verdict(monkeypatch, tmp_path):
    import json
    sent = {}

    def opener(req, timeout):
        sent["req"], sent["body"] = req, json.loads(req.data)
        return _Reply(json.dumps({"choices": [{"message": {"content": "**Verdict: bots agree**\nping @connabyss"}}]}).encode())
    ok, out = _ask(monkeypatch, tmp_path, opener, bots="b" * 50000, diff="d" * 50000)
    assert ok and sent["req"].full_url == ASK.URL
    assert sent["req"].get_header("Authorization") == "Bearer t0ken"
    assert sent["body"]["model"] == "openai/gpt-4.1"
    # both files are cut so the request fits the free tier's 8k-token input cap
    assert len(sent["body"]["messages"][1]["content"]) < 25000
    verdict = (out / "verdict.md").read_text(encoding="utf-8")
    # a verdict never pings anyone
    assert verdict.startswith("**Verdict: bots agree**") and "@connabyss" not in verdict and "@\u200bconnabyss" in verdict


def test_referee_without_github_models_writes_no_verdict(monkeypatch, tmp_path, capsys):
    import urllib.error

    def opener(req, timeout):
        raise urllib.error.HTTPError(ASK.URL, 429, "Too Many Requests", {}, None)
    ok, out = _ask(monkeypatch, tmp_path, opener)
    assert not ok and not (out / "verdict.md").exists()
    assert "::warning::" in capsys.readouterr().out
