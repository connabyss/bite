"""Tests for the PF bot sandbox (bot/pf_sandbox.py). No network, no model, no Node: all faked."""

import json
import sys
from pathlib import Path

import pytest

BOT = Path(__file__).parent.parent / "bot"
sys.path.insert(0, str(BOT))
import pf_sandbox as sb  # noqa: E402
import pf_teammate as t  # noqa: E402

GOOD = {"x = 1 / 7\nshow x": "…857142857143  (this is 1/7)", "show 1 / 13": "…923076923077  (this is 1/13)"}


@pytest.fixture
def fake(monkeypatch):
    """A tiny engine: programs in GOOD run and print their line, everything else stops with an error."""
    def run_pf(clone, prog):
        prog = prog.strip()
        return (True, GOOD[prog]) if prog in GOOD else (False, "error: line 1: nope")
    monkeypatch.setattr(t, "run_pf", run_pf)
    answers = {"model": "x = 1 / 7\nshow x"}
    monkeypatch.setattr(t, "ask_model", lambda url, task: answers["model"])

    def no_network(*a, **k):
        raise AssertionError("the sandbox must never reach the network")
    monkeypatch.setattr(t.urllib.request, "urlopen", no_network)
    return answers


def test_a_broken_example_with_a_right_fix(fake):
    row = sb.try_example(Path("."), "u", {"name": "p", "broken": "x = 1 / 7\nprint x", "ref": "x = 1 / 7\nshow x"})
    assert not row["broken_runs"] and row["fix_runs"] and row["fix_shown"] and row["right"] is True
    assert "sandbox" in row["body"]


def test_a_fix_that_runs_but_prints_something_else_is_not_right(fake):
    fake["model"] = "show 1 / 13"
    row = sb.try_example(Path("."), "u", {"name": "p", "broken": "print x", "ref": "x = 1 / 7\nshow x"})
    assert row["fix_runs"] and row["right"] is False


def test_a_fix_that_does_not_run_is_never_shown(fake):
    fake["model"] = "still broken"
    row = sb.try_example(Path("."), "u", {"name": "p", "broken": "print x"})
    assert row["fix_tried"] and not row["fix_runs"] and not row["fix_shown"] and row["right"] is None


def test_an_example_that_already_runs_gets_no_fix(fake):
    row = sb.try_example(Path("."), "u", {"name": "p", "broken": "show 1 / 13", "ref": "show 1 / 13"})
    assert row["broken_runs"] and not row["fix_tried"] and row["right"] is True


def test_an_example_that_runs_but_prints_something_else_is_not_right(fake):
    row = sb.try_example(Path("."), "u", {"name": "p", "broken": "show 1 / 13", "ref": "x = 1 / 7\nshow x"})
    assert row["broken_runs"] and not row["fix_tried"] and row["right"] is False


def test_a_fix_that_repeats_the_broken_program_still_counts_as_tried(fake):
    fake["model"] = "print x"
    row = sb.try_example(Path("."), "u", {"name": "p", "broken": "print x", "ref": "x = 1 / 7\nshow x"})
    assert row["fix_tried"] and not row["fix_runs"] and row["right"] is False
    assert "| p | fix doesn't run (not shown) |" in sb.report([row])


def test_questions_are_scored_against_the_ref(fake):
    fake["model"] = "show 1 / 13"
    right = sb.try_question(Path("."), "u", {"name": "q", "question": "how do I show 1/13?", "ref": "show 1 / 13"})
    fake["model"] = "nope"
    quiet = sb.try_question(Path("."), "u", {"name": "q2", "question": "can you confirm it's open"})
    assert right["answered"] and right["right"] and right["out"] == GOOD["show 1 / 13"]
    assert not quiet["answered"] and quiet["right"]


def test_a_ref_that_does_not_run_is_a_broken_case(fake):
    with pytest.raises(ValueError):
        sb.try_example(Path("."), "u", {"name": "p", "broken": "print x", "ref": "also broken"})


def test_the_report_counts_and_lists_every_case(fake):
    rows = [sb.try_example(Path("."), "u", {"name": "p", "broken": "print x", "ref": "x = 1 / 7\nshow x"}),
            sb.try_question(Path("."), "u", {"name": "q", "question": "how do I show 1/7?", "ref": "x = 1 / 7\nshow x"})]
    text = sb.report(rows)
    assert "Fix tried 1, fix runs 1, fix prints what was meant 1" in text
    assert "| p | fix runs, prints what was meant |" in text and "| q | answered, right |" in text
    assert t.MARK not in text


def test_the_shipped_cases_are_well_formed():
    cases = json.loads((BOT / "pf_sandbox_cases.json").read_text(encoding="utf-8"))
    names = [c["name"] for c in cases["examples"] + cases["questions"]]
    assert len(names) == len(set(names))
    assert all(c.get("broken") for c in cases["examples"]) and all(c.get("question") for c in cases["questions"])


def test_the_sandbox_has_no_way_to_post():
    src = (BOT / "pf_sandbox.py").read_text(encoding="utf-8")
    assert "night_clerk" not in src and "GitHub(" not in src and "post_or_edit" not in src and "token" not in src.lower()
