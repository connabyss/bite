"""CodeRabbit on bite PR 436: with Python's own unittest as the runner, a run that found no test at all must never
read as an answer. Not in the paid claim step (a claim file with only a bare `def test_...`, which unittest skips,
"held"), not in the history check (taking out a package's __init__.py hides every test from unittest's discovery,
and that empty run "noticed" the change), and exit 5 only means "no tests collected" when pytest itself ran.
No key, no network."""

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import recent  # noqa: E402

RECENT = str(Path(__file__).resolve().parent.parent / "recent.py")
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]


def test_a_claim_file_unittest_finds_no_test_in_never_holds(tmp_path):
    (tmp_path / "test_bite_claim.py").write_text("def test_broken():\n    assert False\n", encoding="utf-8")
    cmd = f'"{sys.executable}" -m unittest test_bite_claim.py'
    p = subprocess.run([sys.executable, "-m", "unittest", "test_bite_claim.py"], cwd=tmp_path, capture_output=True,
                       text=True, encoding="utf-8", timeout=60)
    run = (p.returncode, p.stdout + p.stderr)  # Python 3.10/3.11: exit 0 "Ran 0 tests"; 3.12+: exit 5 "NO TESTS RAN"
    assert recent.claim_ran_nothing([0], cmd, [run, run]), run


def test_a_claim_test_that_ran_still_counts():
    out = "F\n======\nFAIL: test_total\n----\nRan 1 test in 0.001s\n\nFAILED (failures=1)\n"
    assert not recent.claim_ran_nothing([0], "python3 -m unittest", [(1, out), (1, out)])
    assert not recent.claim_ran_nothing([0], "python3 -m unittest", [(0, "Ran 2 tests in 0.0s\n\nOK\n")] * 2)
    # a claim asserted in setUpClass that fails: "Ran 0 tests" too, but it failed, so the judge must see it
    setup = "E\n======\nERROR: setUpClass (test_bite_claim.TestClaim)\nAssertionError\n----\nRan 0 tests in 0.001s\n\nFAILED (errors=1)\n"
    assert not recent.claim_ran_nothing([0], "python3 -m unittest", [(1, setup), (1, setup)])


def test_a_claim_rerun_on_todays_code_that_ran_no_test_tells_nothing():
    # CodeRabbit on PR 436: the rerun on today's code took an empty unittest run as "fixed since" (exit 0, Python
    # 3.11) or "STILL BROKEN" (exit 5, Python 3.12+); neither is known
    cmd = "python3 -m unittest test_bite_claim.py"
    for rc, out in ((0, "Ran 0 tests in 0.000s\n\nOK\n"), (5, "Ran 0 tests in 0.000s\n\nNO TESTS RAN\n")):
        assert recent.today_verdict([0], cmd, rc, out).startswith("can't tell"), (rc, out)
    assert recent.today_verdict([0], cmd, 0, "Ran 1 test in 0.0s\n\nOK\n") == "fixed since"
    assert recent.today_verdict([0], cmd, 1, "Ran 1 test in 0.0s\n\nFAILED (failures=1)\n") == "STILL BROKEN"


def test_only_pytest_itself_makes_exit_5_mean_no_tests():
    for cmd in ('"/tmp/my venv/bin/pytest" -q', "pytest", "py.test -x", "python3 -m pytest -q", "python -mpytest",
                r'"C:\Program Files\Python\python.exe" -m pytest', "uv run pytest", "poetry run pytest -q",
                "FOO=1 pytest", "cd sub && python -m pytest", "python -X utf8 -m pytest", "python3 -W error -m pytest",
                "python -Xdev -m pytest", "pytest && echo done", "cd sub; pytest -q"):
        assert recent.runs_pytest(cmd), cmd
    for cmd in ("python runner.py pytest", "python3 run_pytest_suite.py", "make test", "npm test",
                "python -m unittest", "tox -e pytest", "python -c 'import pytest'", "",
                "python runner.py && pytest", "pytest && python check.py", "python -X utf8 runner.py pytest"):
        assert not recent.runs_pytest(cmd), cmd


def test_taking_out_a_package_marker_that_hides_every_test_is_not_a_catch(tmp_path):
    root = tmp_path / "shop"
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    test = ("import unittest\n\nfrom shop.core import total\n\n\nclass TestTotal(unittest.TestCase):\n"
            "    def test_total(self):\n        self.assertEqual(total([1, 2]), 3)\n")
    start = {"shop/core.py": "def total(xs):\n    return sum(xs)\n", "shop/tests/__init__.py": "", "shop/tests/test_core.py": test}
    # the fix makes shop a package, so unittest's discovery finally walks into shop/tests: taken out, no test is found
    steps = (("Start", start), ("Fix test discovery for the shop tests", {"shop/__init__.py": "from .core import total  # noqa: F401\n"}))
    for msg, files in steps:
        for name, text in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text, encoding="utf-8", newline="\n")
        subprocess.run([*GIT, "add", "-A"], cwd=root, check=True)
        subprocess.run([*GIT, "commit", "-q", "-m", msg], cwd=root, check=True)
    (root / ".bite.ini").write_text(f'[bite]\ntest_command = "{sys.executable}" -m unittest\n', encoding="utf-8")
    p = subprocess.run([sys.executable, RECENT, "--free", "--json", "--any"], cwd=root, capture_output=True, text=True,
                       encoding="utf-8", timeout=300, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    commits = json.loads(p.stdout)["commits"]
    c = next(c for c in commits if c["subject"].startswith("Fix test discovery"))
    assert c["result"] != "noticed" and "no tests ran" in json.dumps(c), (c, p.stderr[-2000:])
