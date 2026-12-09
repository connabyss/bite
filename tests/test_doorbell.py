"""Offline checks for .github/doorbell.py: made-up timelines, no network. Runs under pytest or on its own
(python3 tests/<this file>)."""
import datetime as dt
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "doorbell", Path(__file__).resolve().parent.parent / ".github" / "doorbell.py")
db = importlib.util.module_from_spec(spec)
spec.loader.exec_module(db)

ME = "connabyss"
NOW = dt.datetime(2026, 12, 9, 12, tzinfo=dt.timezone.utc)


def ts(hour, day=9):
    return f"2026-12-{day:02d}T{hour:02d}:00:00Z"


def item(by="alice", hour=1, day=9, labeled=False, state="open", closed=None):
    return {"user": {"login": by, "type": "Bot" if by.endswith("[bot]") else "User"}, "created_at": ts(hour, day),
            "labels": [{"name": db.LABEL}] if labeled else [], "state": state, "closed_at": closed}


def said(who, hour, day=9):
    return {"event": "commented", "user": {"login": who, "type": "Bot" if who.endswith("[bot]") else "User"},
            "created_at": ts(hour, day)}


def what(it, events=()):
    return db.decide(it, list(events), ME, NOW)


def test_a_new_outside_issue_rings_and_my_reply_clears_it():
    assert what(item()) == "ring"
    assert what(item(labeled=True)) is None  # already ringing: nothing to do
    assert what(item(labeled=True), [said(ME, 2)]) == "clear"


def test_their_answer_to_my_reply_rings_again():
    assert what(item(), [said(ME, 2), said("alice", 3)]) == "ring"


def test_bots_and_my_own_items_stay_quiet():
    assert what(item(by=ME)) is None
    assert what(item(by="dependabot[bot]")) is None
    assert what(item(by=ME), [said("coderabbitai[bot]", 3)]) is None
    assert what(item(by=ME), [said("bob", 3)]) == "ring"  # a person commenting on my own issue still rings


def test_old_outside_activity_does_not_ring_but_an_old_bell_keeps_ringing():
    assert what(item(day=1)) is None
    assert what(item(day=1, labeled=True)) is None


def test_closing_or_merging_answers_it_but_a_later_comment_rings():
    closed = item(labeled=True, state="closed", closed=ts(5))
    assert what(closed) == "clear"
    assert what(item(state="closed", closed=ts(5)), [said("alice", 6)]) == "ring"
    assert what(item(by=ME, labeled=True, state="closed", closed=ts(5))) == "clear"  # nobody outside at all


def test_a_push_or_a_review_by_them_counts_and_a_mention_of_me_does_not():
    push = {"event": "committed", "committer": {"date": ts(4)}}
    review = {"event": "reviewed", "user": {"login": "bob", "type": "User"}, "submitted_at": ts(4)}
    mention = {"event": "mentioned", "actor": {"login": ME}, "created_at": ts(5)}
    assert what(item(), [said(ME, 2), push]) == "ring"
    assert what(item(), [said(ME, 2), review]) == "ring"
    assert what(item(labeled=True), [mention]) is None


def test_the_bell_going_on_is_not_me_acting_but_me_taking_it_off_is():
    on = {"event": "labeled", "actor": {"login": ME}, "label": {"name": db.LABEL}, "created_at": ts(2)}
    off = {"event": "unlabeled", "actor": {"login": ME}, "label": {"name": db.LABEL}, "created_at": ts(2)}
    other = {"event": "labeled", "actor": {"login": ME}, "label": {"name": "bug"}, "created_at": ts(2)}
    assert what(item(), [on]) == "ring"
    assert what(item(labeled=True), [off]) == "clear"
    assert what(item(labeled=True), [other]) == "clear"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("ok")
