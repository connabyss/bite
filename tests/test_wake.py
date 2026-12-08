"""wake.py: Night Clerk starts a listed workflow only when GitHub's timer skipped it."""
import sys
from datetime import datetime, timezone
from pathlib import Path

BOT = Path(__file__).resolve().parent.parent / "bot"
sys.path.insert(0, str(BOT))
import night_clerk  # noqa: E402
import wake as w  # noqa: E402

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc).timestamp()


def at(minutes_ago, status="completed"):
    t = datetime.fromtimestamp(NOW - minutes_ago * 60, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"created_at": t, "status": status}


class GH:
    def __init__(self, runs):
        self.runs, self.posts = runs, []

    def get(self, path):
        if path.endswith("/connabyss/connabyss"):
            return {"default_branch": "main"}
        return {"workflow_runs": self.runs}

    def post(self, path, data):
        self.posts.append((path, data))
        return ""


CFG = {"jobs": {"wake": True}, "wake": [{"repo": "connabyss/connabyss", "workflow": "room.yml", "every_minutes": 32}]}


def go(gh, cfg=CFG, state=None, now=NOW):
    logs, state = [], {} if state is None else state
    w.run(cfg, state, now, logs.append, lambda repo: gh)
    return logs, state


def test_starts_a_workflow_github_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(w, "HERE", tmp_path)
    gh = GH([at(50), at(90)])
    logs, state = go(gh)
    assert gh.posts == [("/repos/connabyss/connabyss/actions/workflows/room.yml/dispatches", {"ref": "main"})]
    assert state["wake"]["connabyss/connabyss/room.yml"] == NOW


def test_leaves_it_alone_when_a_run_is_recent_or_going(tmp_path, monkeypatch):
    monkeypatch.setattr(w, "HERE", tmp_path)
    for runs in ([at(10)], [at(5, "queued"), at(80)], [at(1, "in_progress")]):
        gh = GH(runs)
        go(gh)
        assert gh.posts == []


def test_does_not_start_it_twice_in_one_slot(tmp_path, monkeypatch):
    monkeypatch.setattr(w, "HERE", tmp_path)
    gh = GH([at(50)])  # GitHub hasn't listed the run we started yet
    _, state = go(gh)
    go(gh, state=state, now=NOW + 300)
    assert len(gh.posts) == 1


def test_off_switches_and_odd_entries_start_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(w, "HERE", tmp_path)
    gh = GH([at(500)])
    go(gh, cfg={**CFG, "jobs": {"wake": False}})
    go(gh, cfg={**CFG, "dry_run": True})
    for bad in ({"repo": "connabyss/connabyss", "workflow": "../x.yml", "every_minutes": 30},
                {"repo": "connabyss/connabyss", "workflow": "room.yml", "every_minutes": 2},
                {"repo": "a/b/c", "workflow": "room.yml", "every_minutes": 30}):
        go(gh, cfg={"jobs": {"wake": True}, "wake": [bad]})
    (tmp_path / "WAKE_OFF").write_text("", encoding="utf-8")
    go(gh)
    assert gh.posts == []


def test_night_clerk_lets_it_start_workflows_and_nothing_more():
    assert night_clerk.write_allowed("POST", "/repos/connabyss/connabyss/actions/workflows/room.yml/dispatches")
    assert not night_clerk.write_allowed("POST", "/repos/connabyss/connabyss/actions/runs/1/rerun")
    assert not night_clerk.write_allowed("POST", "/repos/connabyss/connabyss/actions/workflows/../x/dispatches")
