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


def test_is_setup_does_not_take_code_whose_name_ends_a_test_file_in_the_command():
    # "decide.py" sits inside "test_routing_decide.py": a substring match skipped the code that test checks as setup,
    # and Bite then said 0 commits changed code.
    cfg = SimpleNamespace(test_cmd="python -m pytest tests/unit/test_routing_decide.py tests\\unit\\test_core.py",
                          test_setup=[])
    assert not repo.is_setup("src/gateway/routing/decide.py", cfg)
    assert not repo.is_setup("core.py", cfg)
    assert repo.is_setup("tests/unit/test_routing_decide.py", cfg)  # the files it names still count
    assert repo.is_setup("tests/unit/test_core.py", cfg)  # also through Windows separators
    assert repo.is_setup("scripts/run.sh", SimpleNamespace(test_cmd='sh -c "scripts/run.sh --fast"', test_setup=[]))
    # a quoted runner whose name has a space is still one name
    spaced = SimpleNamespace(test_cmd='python "scripts/check suite.py"', test_setup=[])
    assert repo.is_setup("scripts/check suite.py", spaced)
    assert not repo.is_setup("src/suite.py", spaced)  # a piece of that name is not a name
    assert repo.is_setup("ci/run.sh", SimpleNamespace(test_cmd="bash -lc 'ci/run.sh -q'", test_setup=[]))
    assert repo.is_setup("tools/run,ci.py", SimpleNamespace(test_cmd="python tools/run,ci.py", test_setup=[]))
    # only a shell's -c takes a script: another program's -c argument stays one word
    not_a_shell = SimpleNamespace(test_cmd='python run_tests.py -c "cases suite.py"', test_setup=[])
    assert not repo.is_setup("src/suite.py", not_a_shell)
    nested = SimpleNamespace(test_cmd="sh -c \"python 'scripts/check suite.py' --fast\"", test_setup=[])
    assert repo.is_setup("scripts/check suite.py", nested)
    assert not repo.is_setup("src/suite.py", nested)
    # a shell's own options may come before its -c
    bash_opts = SimpleNamespace(test_cmd="bash -e -o pipefail -c 'python ci/check.py --fast'", test_setup=[])
    assert repo.is_setup("ci/check.py", bash_opts)
    python_opts = SimpleNamespace(test_cmd='python -u run_tests.py -c "cases suite.py"', test_setup=[])
    assert not repo.is_setup("src/suite.py", python_opts)
