"""The bot autofix pushes to pull request branches with the repo's API key, so it must stay capped, never touch
forks or other people's pull requests, and stop after two rounds. Offline: GitHub is faked."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FLOW = (ROOT / ".github" / "workflows" / "bot-autofix.yml").read_text(encoding="utf-8")
GATHER = ROOT / ".github" / "scripts" / "autofix_gather.py"


def test_workflow_is_capped_and_gated():
    assert "--model sonnet" in FLOW and "--max-turns 30" in FLOW and "--max-budget-usd 1.00" in FLOW
    assert "timeout-minutes:" in FLOW and "cancel-in-progress: true" in FLOW
    assert FLOW.count("anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}") == 1
    assert "HAS_KEY: ${{ secrets.ANTHROPIC_API_KEY != '' }}" in FLOW
    # the gate runs from the default branch, and claude-code-action must be told which bots may start it
    assert "ref: ${{ github.event.repository.default_branch }}" in FLOW
    assert "allowed_bots: coderabbitai" in FLOW
    assert "WebFetch" in FLOW.split("--disallowedTools", 1)[1].splitlines()[0]
    assert "git push --force" not in FLOW


def load(tmp_path, monkeypatch, pr, commits=(), reviews=(), threads=(), talk=()):
    monkeypatch.setenv("REPO", "o/r")
    monkeypatch.setenv("PR", "7")
    monkeypatch.setenv("AUTOFIX_OUT", str(tmp_path / "out"))
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "gh_out"))
    spec = importlib.util.spec_from_file_location("autofix_gather", GATHER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    pages = {"repos/o/r/pulls/7/commits": list(commits), "repos/o/r/pulls/7/reviews": list(reviews),
             "repos/o/r/issues/7/comments": list(talk)}
    mod.api = lambda path: pages[path]
    mod.threads = lambda: list(threads)
    mod.gh = lambda *args: json.dumps(pr) if args == ("api", "repos/o/r/pulls/7") else ""
    return mod


def outputs(tmp_path):
    return dict(line.split("=", 1) for line in (tmp_path / "gh_out").read_text(encoding="utf-8").split())


PR = {"state": "open", "user": {"login": "connabyss"}, "head": {"ref": "fix-x", "repo": {"full_name": "o/r"}}}
COMMIT = {"commit": {"message": "fix: x", "committer": {"date": "2026-11-29T01:00:00Z"}}}
ROUND = {"commit": {"message": "fix: bots\n\nBot-autofix-round: 1", "committer": {"date": "2026-11-29T02:00:00Z"}}}
REVIEW = {"user": {"login": "coderabbitai[bot]"}, "state": "COMMENTED", "submitted_at": "2026-11-29T03:00:00Z",
          "body": "**Actionable comments posted: 1**"}
THREAD = {"id": "T1", "isResolved": False, "isOutdated": False, "path": "a.py", "line": 3,
          "comments": {"nodes": [{"databaseId": 11, "body": "None crashes here", "createdAt": "2026-11-29T03:00:00Z",
                                  "author": {"login": "coderabbitai[bot]"}}]}}


def test_runs_on_an_open_bot_thread(tmp_path, monkeypatch):
    assert load(tmp_path, monkeypatch, PR, [COMMIT], [REVIEW], [THREAD]).main()
    out = outputs(tmp_path)
    assert out["run"] == "true" and out["round"] == "1" and out["head_ref"] == "fix-x"
    assert json.loads((tmp_path / "out" / "threads.json").read_text(encoding="utf-8"))[0]["comment_id"] == 11
    assert "None crashes here" in (tmp_path / "out" / "bots.md").read_text(encoding="utf-8")


def test_never_touches_forks_or_other_peoples_pull_requests(tmp_path, monkeypatch):
    fork = dict(PR, head={"ref": "x", "repo": {"full_name": "stranger/r"}})
    assert not load(tmp_path, monkeypatch, fork, [COMMIT], [REVIEW], [THREAD]).main()
    stranger = dict(PR, user={"login": "stranger"})
    assert not load(tmp_path, monkeypatch, stranger, [COMMIT], [REVIEW], [THREAD]).main()
    assert outputs(tmp_path)["run"] == "false"


def test_stops_after_two_rounds(tmp_path, monkeypatch):
    assert load(tmp_path, monkeypatch, PR, [COMMIT, ROUND], [REVIEW], [THREAD]).main()
    assert outputs(tmp_path)["round"] == "2"
    assert not load(tmp_path, monkeypatch, PR, [COMMIT, ROUND, ROUND], [REVIEW], [THREAD]).main()


def test_quiet_when_threads_are_resolved_or_already_answered(tmp_path, monkeypatch):
    resolved = dict(THREAD, isResolved=True)
    # the review's ask came before a later push, so it is already dealt with
    late = dict(COMMIT, commit={"message": "fix: y", "committer": {"date": "2026-11-29T04:00:00Z"}})
    assert not load(tmp_path, monkeypatch, PR, [late], [REVIEW], [resolved]).main()
    summary = {"user": {"login": "github-actions[bot]"}, "updated_at": "2026-11-29T05:00:00Z",
               "body": "<!-- bot-autofix -->\n<!-- handled: [11] -->\nFixed 1."}
    assert not load(tmp_path, monkeypatch, PR, [late], [REVIEW], [THREAD], [summary]).main()
