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
