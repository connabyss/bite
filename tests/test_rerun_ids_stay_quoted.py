"""A parametrized pytest id can hold whatever its test printed. Bite reruns failed tests by putting their ids back
on the command line inside double quotes, so an id like test_x[$(id)] would have run `id` in the shell, and
test_y[a"b] was cut short at the quote. Ids like those now make Bite rerun the whole suite instead. Found by the
fuzzer's rerun target (tests/fuzz_atheris.py). No key, no network."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import recent  # noqa: E402


@pytest.mark.parametrize("bad", ["test_x[$(id)]", "test_x[`id`]", 'test_y[a"b]', "test_z[%PATH%]", "test_w[a\\b]",
                                 "test_v[${HOME}]", "test_u[!x]"])
def test_an_id_the_shell_would_read_reruns_the_whole_suite(tmp_path, bad):
    out = f"FAILED tests/t.py::test_ok - boom\nFAILED tests/t.py::{bad} - boom\n"
    assert recent.only_these("python -m pytest -q", out, tmp_path) == ""


def test_plain_and_parametrized_ids_still_rerun_alone(tmp_path):
    out = ("FAILED tests/t.py::test_ok - boom\nERROR tests/t.py::TestCart::test_add[1-2.5-x,y] - boom\n"
           "FAILED tests/t.py::test_neg[-1] - boom\n")
    cmd = recent.only_these("python -m pytest -q", out, tmp_path)
    assert cmd == ('python -m pytest -q "tests/t.py::test_ok" "tests/t.py::TestCart::test_add[1-2.5-x,y]" '
                   '"tests/t.py::test_neg[-1]"')


def test_the_fuzzer_oracles_catch_what_they_should(tmp_path):
    """The fuzzer's own checks (tests/fuzz_oracle.py), without atheris: a symlink out of the project, .git and a
    secret are unsafe paths; an id inside quotes with $( is an unsafe rerun, and so is a name the output never
    printed."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from fuzz_oracle import path_safe, rerun_safe
    project, outside = tmp_path / "p", tmp_path / "outside"
    (project / "sub").mkdir(parents=True)
    outside.mkdir()
    try:
        (project / "link_out").symlink_to(outside, target_is_directory=True)
        assert not path_safe(project, "link_out/x.py", ["key.txt"])
    except OSError:
        pass  # Windows without symlink rights
    assert path_safe(project, "sub/x.py", ["key.txt"])
    for bad in ("../x.py", str(outside / "x.py"), ".git/config", "sub/KEY.TXT", ".env.local"):
        assert not path_safe(project, bad, ["key.txt", ".env"]), bad
    out = "FAILED t.py::test_x[$(id)] - boom\n"
    assert not rerun_safe("pytest", 'pytest "t.py::test_x[$(id)]"', out)
    assert not rerun_safe("pytest", 'pytest "t.py::test_never_ran"', out)
    assert rerun_safe("pytest", 'pytest "t.py::test_ok"', "FAILED t.py::test_ok - boom")
    assert rerun_safe("go test ./...", 'go test -run "^(TestA|TestB)$" ./...', "--- FAIL: TestA\n--- FAIL: TestB")


def test_an_id_with_spaces_is_read_whole_and_refused(tmp_path):
    """pytest prints test_x[1 2] with its space; the id used to be cut at the space into test_x[1."""
    out = "FAILED tests/t.py::test_x[1 2] - boom\nFAILED tests/t.py::test_ok\n"
    assert recent.failed_ids(out) == ["tests/t.py::test_x[1 2]", "tests/t.py::test_ok"]
    assert recent.only_these("python -m pytest -q", out, tmp_path) == ""


def test_setting_tests_aside_never_builds_a_deselect_the_shell_would_read(tmp_path, monkeypatch):
    """The set-aside step (tests that fail with nothing taken out get --deselect) used the same ids, and its command
    also goes into FREE_REPORT.md's rerun recipe. An id like test_x[$(id)] now means no set-aside at all."""
    import bite
    ini = tmp_path / "b.ini"
    ini.write_text(f"[bite]\nproject_folder = {tmp_path}\ntest_command = python -m pytest -q\n", encoding="utf-8")
    cfg = bite.Config(ini)
    ran = []
    monkeypatch.setattr(recent.repo, "git", lambda *a, **k: "")
    monkeypatch.setattr(recent, "pass_today", lambda *a, **k: True)
    monkeypatch.setattr(recent, "run_tests", lambda sub, *a, **k: ran.append(sub.test_cmd) or {"ok": True, "out": "3 passed"})
    monkeypatch.setattr(recent, "doing", lambda *a, **k: None)
    now = {"out": "FAILED tests/t.py::test_x[$(id)] - boom\n1 failed, 3 passed\n"}
    assert recent.set_aside(tmp_path, {"sha": "abc", "test_code": []}, cfg, tmp_path, now) is None
    assert not ran
    now = {"out": "FAILED tests/t.py::test_x[1] - boom\n1 failed, 3 passed\n"}
    assert recent.set_aside(tmp_path, {"sha": "abc", "test_code": []}, cfg, tmp_path, now) is not None
    assert ran == ['python -m pytest -q --deselect "tests/t.py::test_x[1]"']


def test_the_rerun_oracle_wants_whole_names():
    """The oracle compares whole reported names: a selector cut short at a space isn't one the tests printed."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from fuzz_oracle import rerun_safe
    out = "FAILED tests/t.py::test_x[1 2] - boom\n"
    assert not rerun_safe("pytest", 'pytest "tests/t.py::test_x[1"', out)
    assert rerun_safe("pytest", 'pytest "tests/t.py::test_ok"', "FAILED tests/t.py::test_ok - boom")
    # two spaces before " - " (the fuzzer found it): the id still ends at the last character before them
    assert rerun_safe("pytest", 'pytest "tests/t.py::test_ok"', "FAILED tests/t.py::test_ok  - boom")
    # " - " inside the [param] part is part of the id: a selector cut short there isn't one the tests printed
    assert not rerun_safe("pytest", 'pytest "tests/t.py::test_x[a"', "FAILED tests/t.py::test_x[a  - b] - boom")
    assert not rerun_safe("pytest", 'pytest "tests/t.py::test_x[a"', "FAILED tests/t.py::test_x[a - b] - boom")
    # brackets in the path aren't the test's [param] part
    assert rerun_safe("pytest", 'pytest "tests/[s]/t.py::test_x"', "FAILED tests/[s]/t.py::test_x - AssertionError: [1]")
    assert rerun_safe("pytest", 'pytest "tests/[s]/t.py::test_x[a  - b]"', "FAILED tests/[s]/t.py::test_x[a  - b] - boom")
    assert rerun_safe("cargo test", "cargo test -- --exact tests::rounds", "test tests::rounds ... FAILED")
    assert rerun_safe("dotnet test", 'dotnet test --filter "FullyQualifiedName=Shop.A"', "  Failed Shop.A [1 ms]")


def test_an_id_cut_short_at_an_inner_dash_is_refused(tmp_path):
    """test_x[a - b] is read up to the first " - " as test_x[a: its bracket never closes, so it can't be the id."""
    out = "FAILED tests/t.py::test_x[a - b] - boom\nFAILED tests/t.py::test_ok - boom\n"
    assert recent.only_these("python -m pytest -q", out, tmp_path) == ""
    out = "FAILED tests/t.py::test_x[a-b] - boom\nFAILED tests/t.py::test_y[a[1]] - boom\n"
    assert recent.only_these("python -m pytest -q", out, tmp_path).endswith(
        '"tests/t.py::test_x[a-b]" "tests/t.py::test_y[a[1]]"')


def test_a_huge_summary_line_is_read_in_one_pass():
    """Test output is the project's, and Bite reads it after the run, past the test timeout. A long line of spaces
    used to make the summary pattern backtrack; now it's one linear scan."""
    import time
    out = "FAILED tests/t.py::test_x" + " " * 200_000 + "x\n" + "FAILED " + "a" * 200_000 + "\n"
    start = time.perf_counter()
    assert recent.failed_ids(out) == ["tests/t.py::test_x" + " " * 200_000 + "x"]
    assert time.perf_counter() - start < 2
