"""Offline checks for .github/feedback_followup.py: made-up issues, no network."""
import datetime as dt
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "feedback_followup", Path(__file__).resolve().parent.parent / ".github" / "feedback_followup.py")
ff = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ff)

BODY = ("Intro.\n\n**Who I'm asking.** Anyone is welcome. Pinging @alice, @bob-2 and @connabyss, "
        "plus @alice again.\n\nLonger write-ups welcome, mail me@example.com or @carol.")
ISSUE = {"created_at": "2026-12-10T00:00:00Z", "body": BODY}
LATER = dt.datetime(2026, 12, 17, 1, tzinfo=dt.timezone.utc)


def c(login, body="report", kind="User"):
    return {"user": {"login": login, "type": kind}, "body": body}


def test_asked_reads_only_the_who_paragraph():
    assert ff.asked(BODY) == ["alice", "bob-2"]


def test_no_reminder_before_seven_days():
    assert ff.reminder(ISSUE, [], dt.datetime(2026, 12, 16, 23, tzinfo=dt.timezone.utc)) is None


def test_reminder_pings_only_people_who_have_not_written():
    text = ff.reminder(ISSUE, [c("Alice"), c("connabyss", "thanks!"), c("github-actions[bot]", kind="Bot")], LATER)
    assert ff.MARK in text and "@bob-2" in text and "@alice" not in text
    assert "One person has written in" in text


def test_reminder_posts_only_once():
    assert ff.reminder(ISSUE, [c("github-actions[bot]", ff.MARK + " hi", "Bot")], LATER) is None


def test_a_pasted_marker_does_not_silence_the_reminder():
    assert ff.reminder(ISSUE, [c("mallory", ff.MARK)], LATER) is not None


def test_two_notes_from_one_person_count_once():
    assert "One person has written in" in ff.reminder(ISSUE, [c("alice"), c("alice", "more")], LATER)


def test_only_the_bots_own_eyes_count_as_seen():
    assert ff.needs_eyes([])
    assert ff.needs_eyes([{"user": {"login": "mallory"}, "content": "eyes"}, {"user": {"login": ff.BOT}, "content": "+1"}])
    assert not ff.needs_eyes([{"user": {"login": ff.BOT}, "content": "eyes"}])


def test_reminder_with_no_reports_and_everyone_written():
    assert "Nobody has written in yet" in ff.reminder(ISSUE, [], LATER)
    text = ff.reminder(ISSUE, [c("alice"), c("bob-2")], LATER)
    assert "2 people have written in" in text and "@" not in text.split(ff.MARK)[1]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("feedback follow-up checks: all passed")
