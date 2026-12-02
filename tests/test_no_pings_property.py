"""Property tests for the mention breaker (Hypothesis makes up thousands of commit titles). Every title Bite quotes
must come out the same except for invisible word joiners, and outside code no mention may survive."""
from pathlib import Path
import sys

import pytest

pytest.importorskip("hypothesis")  # in .[test]; Bite's own Action installs only pytest, so skip there
from hypothesis import given, settings, strategies as st  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import recent  # noqa: E402

TITLES = st.text(alphabet=st.sampled_from(list("ab @-_`\\<>!/ \t|.")) | st.characters(), max_size=40)


@settings(max_examples=400, deadline=None)
@given(TITLES)
def test_only_word_joiners_are_added_and_twice_is_the_same_as_once(title):
    title = title.replace("⁠", "")
    once = recent.unping(title)
    assert once.replace("⁠", "") == title
    assert recent.unping(once) == once


@settings(max_examples=400, deadline=None)
@given(TITLES)
def test_with_no_code_no_mention_survives(title):
    title = title.replace("`", "").replace("⁠", "")
    assert not recent.MENTION.search(recent.unping(title))
    assert not recent.MENTION.search(recent.summary_table([{"sha": "c" * 40, "subject": title, "result": "held",
                                                            "label": "ok"}]).split("\n", 2)[2])
