"""Offline checks for .github/stale_claims.py: made-up timelines, no network. Runs under pytest or on its own
(python3 tests/<this file>)."""
import datetime as dt
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "stale_claims", Path(__file__).resolve().parent.parent / ".github" / "stale_claims.py")
sc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sc)

ASSIGNED = {"event": "assigned", "assignee": {"login": "alice"}, "created_at": "2026-12-01T00:00:00Z"}
MARKER = "<!-- stale-claims:nudge:alice:2026-12-01 -->"


def at(day):
    return dt.datetime(2026, 12, day, 1, tzinfo=dt.timezone.utc)


def comment(who, day, body=MARKER):
    return {"event": "commented", "user": {"login": who}, "body": body, "created_at": f"2026-12-{day:02d}T00:00:00Z"}


def what(events, day):
    return sc.decide([ASSIGNED, *events], "alice", at(day))[0]


def test_quiet_claims_get_a_nudge_on_day_seven():
    assert what([], 7) is None
    assert what([], 8) == "nudge"


def test_a_nudge_on_day_seven_frees_the_claim_on_day_ten():
    assert what([comment(sc.BOT, 8)], 10) is None
    assert what([comment(sc.BOT, 8)], 11) == "free"


def test_a_marker_pasted_by_someone_else_is_not_a_nudge():
    assert what([comment("mallory", 2)], 12) == "nudge"


def test_a_late_nudge_still_gets_its_three_days():
    late = [comment(sc.BOT, 12)]
    assert what(late, 13) is None
    assert what(late, 14) is None
    assert what(late, 15) == "free"


def test_their_own_comment_or_pull_request_counts_as_progress():
    assert what([comment("alice", 5, "still on it")], 13) == "nudge"
    pr = {"event": "cross-referenced", "source": {"issue": {"pull_request": {"url": "pr"}, "user": {"login": "alice"},
                                                            "state": "open"}}}
    assert what([pr], 20) is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
