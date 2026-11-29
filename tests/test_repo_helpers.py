"""Direct tests for two small helpers in repo.py that only ran inside bigger checks: failure_excerpt (the lines a
report shows for a failing test) and is_setup (files that set up the tests, not code under test)."""

import sys
from pathlib import Path
from types import SimpleNamespace

KIT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT))
import repo  # noqa: E402


def test_failure_excerpt_keeps_the_failing_line_and_the_next_one():
    out = "\n".join(["collecting", "ok line", "E   assert 1 == 2", "E   +  where 1 = f()", "stack", "more", "end"])
    assert repo.failure_excerpt(out) == "E   assert 1 == 2\nE   +  where 1 = f()"


def test_failure_excerpt_without_a_hit_returns_the_last_lines():
    out = "\n".join(f"line {i}" for i in range(10))
    assert repo.failure_excerpt(out, 3) == "line 7\nline 8\nline 9"


def test_failure_excerpt_stops_at_n_lines():
    out = "\n".join(f"Error {i}" for i in range(30))
    assert repo.failure_excerpt(out, 5).splitlines() == [f"Error {i}" for i in range(5)]


def test_is_setup_matches_the_test_command_and_the_setup_globs():
    cfg = SimpleNamespace(test_cmd="python run_tests.py", test_setup=["conftest.py", "*.ini"])
    assert repo.is_setup("tools/run_tests.py", cfg)  # a file named in the test command
    assert repo.is_setup("tests/CONFTEST.py", cfg)  # globs ignore case
    assert repo.is_setup("pytest.INI", cfg)
    assert not repo.is_setup("src/app.py", cfg)
