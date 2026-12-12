"""Python projects that keep pytest's settings in pyproject.toml or setup.cfg, with tests a folder or two deeper
(tests/unit/test_api.py), get the pytest command as Bite's guess instead of "no test command found" (issue #251)."""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bite  # noqa: E402

PYTEST = ("python" if bite.WINDOWS else "python3") + " -m pytest -q"


def write(root, name, text=""):
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text, encoding="utf-8")


@pytest.mark.parametrize("name, text", [
    ("pyproject.toml", '[project]\nname = "demo"\n\n[tool.pytest.ini_options]\ntestpaths = ["tests"]\n'),
    ("setup.cfg", "[metadata]\nname = demo\n\n[tool:pytest]\ntestpaths = tests\n"),
])
def test_pytest_settings_table_means_pytest(tmp_path, name, text):
    write(tmp_path, name, text)
    write(tmp_path, "m.py", "def f():\n    return 1\n")
    assert bite.guess_test_command(tmp_path) == PYTEST


def test_issue_251_repro_tests_two_folders_down(tmp_path):
    write(tmp_path, "pyproject.toml", '[tool.pytest.ini_options]\ntestpaths = ["tests"]\n')
    write(tmp_path, "tests/unit/test_a.py")
    assert bite.guess_test_command(tmp_path) == PYTEST


def test_deep_tests_without_any_config(tmp_path):
    write(tmp_path, "tests/unit/api/test_api.py")
    assert bite.guess_test_command(tmp_path) == PYTEST


def test_pyproject_without_pytest_is_no_guess(tmp_path):
    write(tmp_path, "pyproject.toml", '[project]\nname = "demo"\n\n[tool.ruff]\nline-length = 100\n')
    write(tmp_path, "m.py")
    assert bite.guess_test_command(tmp_path) == ""


@pytest.mark.parametrize("raw", [
    "[]",
    '"hello"',
    '{"scripts": ["x"]}',
    '{"scripts": {"test": 5}}',
    "{ broken",
])
def test_non_standard_package_json_does_not_crash_and_falls_through(tmp_path, raw):
    write(tmp_path, "package.json", raw)
    assert bite.guess_test_command(tmp_path) == ""

    write(tmp_path, "Cargo.toml", '[package]\nname = "demo"\n')
    assert bite.guess_test_command(tmp_path) == "cargo test"


def test_npm_cargo_and_go_guesses(tmp_path):
    npm_dir = tmp_path / "npm_real"
    write(npm_dir, "package.json", '{"scripts": {"test": "jest"}}')
    assert bite.guess_test_command(npm_dir) == "npm test"

    npm_init_dir = tmp_path / "npm_init"
    write(npm_init_dir, "package.json", '{"scripts": {"test": "echo \\"Error: no test specified\\" && exit 1"}}')
    assert bite.guess_test_command(npm_init_dir) == ""

    cargo_dir = tmp_path / "cargo"
    write(cargo_dir, "Cargo.toml", '[package]\nname = "demo"\n')
    assert bite.guess_test_command(cargo_dir) == "cargo test"

    go_dir = tmp_path / "go"
    write(go_dir, "go.mod", "module example.com/demo\n")
    assert bite.guess_test_command(go_dir) == "go test ./..."


@pytest.mark.parametrize("filename", ["deno.json", "deno.jsonc"])
def test_deno_config_guesses_deno_test(tmp_path, filename):
    write(tmp_path, filename, "{}\n")
    assert bite.guess_test_command(tmp_path) == "deno test"


def test_package_json_test_script_takes_precedence_over_deno(tmp_path):
    write(tmp_path, "package.json", '{"scripts": {"test": "jest"}}')
    write(tmp_path, "deno.json", "{}\n")
    assert bite.guess_test_command(tmp_path) == "npm test"


def test_package_json_without_test_script_falls_back_to_deno(tmp_path):
    write(tmp_path, "package.json", '{"name": "demo"}')
    write(tmp_path, "deno.json", "{}\n")
    assert bite.guess_test_command(tmp_path) == "deno test"


UNITTEST = ("python" if bite.WINDOWS else "python3") + " -m unittest"


def test_plain_unittest_without_pytest_runs_with_unittest(tmp_path, monkeypatch):
    # 12-12: a newcomer's repo (caesar-cipher: g.py + test_g.py, plain unittest) stopped at "pytest isn't
    # installed for this Python" before Bite checked anything. Python's own runner runs those tests.
    write(tmp_path, "g.py", "def f():\n    return 1\n")
    write(tmp_path, "test_g.py", "import unittest\nfrom g import f\n\nclass T(unittest.TestCase):\n"
                                 "    def test_f(self):\n        self.assertEqual(f(), 1)\n")
    monkeypatch.setattr(bite, "pytest_installed", lambda py: False)
    assert bite.guess_test_command(tmp_path) == UNITTEST
    monkeypatch.setattr(bite, "pytest_installed", lambda py: True)
    assert bite.guess_test_command(tmp_path) == PYTEST, "with pytest installed, pytest stays the guess"


def test_pytest_style_tests_keep_pytest_even_when_it_isnt_installed(tmp_path, monkeypatch):
    monkeypatch.setattr(bite, "pytest_installed", lambda py: False)
    write(tmp_path, "test_a.py", "def test_a():\n    assert True\n")
    assert bite.guess_test_command(tmp_path) == PYTEST, "only pytest finds a bare test function"
    write(tmp_path, "test_a.py", "import unittest\nimport pytest\n")
    assert bite.guess_test_command(tmp_path) == PYTEST
    write(tmp_path, "test_a.py", "import unittest\n")
    write(tmp_path, "conftest.py", "")
    assert bite.guess_test_command(tmp_path) == PYTEST, "a pytest config means pytest"


def test_unittest_fallback_only_when_unittest_would_run_every_test(tmp_path, monkeypatch):
    # CodeRabbit on PR 436: two layouts where `python -m unittest` quietly runs fewer tests than exist.
    monkeypatch.setattr(bite, "pytest_installed", lambda py: False)
    case = "import unittest\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        pass\n"
    write(tmp_path, "test_a.py", case + "\n\ndef test_bare():\n    assert False\n")
    assert bite.guess_test_command(tmp_path) == PYTEST, "unittest never collects a bare test function"
    write(tmp_path, "test_a.py", case + "\n\nclass TestExtra:\n    def test_bad(self):\n        assert False\n")
    assert bite.guess_test_command(tmp_path) == PYTEST, "unittest never collects a plain Test class"
    write(tmp_path, "test_a.py", case)
    write(tmp_path, "tests/test_b.py", case)
    assert bite.guess_test_command(tmp_path) == PYTEST, "unittest's discovery skips tests/ without __init__.py"
    write(tmp_path, "tests/__init__.py", "")
    assert bite.guess_test_command(tmp_path) == UNITTEST
    write(tmp_path, "feature_test.py", case)
    assert bite.guess_test_command(tmp_path) == PYTEST, "unittest only finds test*.py, never feature_test.py"


def test_the_pytest_probe_runs_in_an_empty_folder_of_its_own(monkeypatch):
    # CodeRabbit on PR 436: `python -c` puts the working folder first on sys.path, so a shared temp folder could
    # hold someone else's pytest.py. The probe gets a fresh empty folder instead.
    seen = []
    monkeypatch.setattr(bite.subprocess, "run", lambda cmd, **kw: seen.append(kw["cwd"]) or
                        bite.subprocess.CompletedProcess(cmd, 0))
    assert bite.pytest_installed("python3")
    assert seen and seen[0] != bite.tempfile.gettempdir() and not Path(seen[0]).exists()


def test_the_pytest_probe_ignores_pythonpath(tmp_path, monkeypatch):
    # CodeRabbit on PR 436: the probe runs while Bite reads its settings, outside the test box. A pytest.py
    # reachable through PYTHONPATH must not answer it (or run): the probe runs Python isolated.
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "pytest.py").write_text("print('ran')\n", encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path / "lib"))
    venv = tmp_path / "v"  # a Python with no pytest of its own
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
    py = str(venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python"))
    assert not bite.pytest_installed(py)


@pytest.mark.skipif(sys.platform == "win32", reason="a stand-in python made from a shell script")
def test_the_pytest_probe_still_sees_a_pytest_in_the_users_own_site_folder(tmp_path):
    # CodeRabbit on PR 436: `python -I` also hides the user site folder (pip install --user), which the real test
    # run uses, so a user-installed pytest looked missing and Bite picked unittest. The stand-in Python "has"
    # pytest only when the user site stays on: no -I and no -s.
    fake = tmp_path / "python"
    fake.write_text('#!/bin/sh\nfor a in "$@"; do case "$a" in -I|-s) exit 1;; esac; done\nexit 0\n', encoding="utf-8")
    fake.chmod(0o755)
    assert bite.pytest_installed(str(fake))


def test_the_pytest_probe_starts_the_python_on_path(tmp_path, monkeypatch):
    # Issue 446: on Windows a bare "python" started from a list is looked for in the running Python's own folder
    # first, and a venv's python.exe runs from the base install's folder, so the probe asked the base Python (no
    # pytest) while the tests, run through the shell, use the venv's. The probe starts the PATH match by full path.
    venv_python = str(tmp_path / ".venv" / "Scripts" / "python.EXE")
    seen = []
    monkeypatch.setattr(bite.shutil, "which", lambda name: venv_python if name == "python" else None)
    monkeypatch.setattr(bite.subprocess, "run", lambda cmd, **kw: seen.append(cmd[0]) or
                        bite.subprocess.CompletedProcess(cmd, 0))
    assert bite.pytest_installed("python")
    assert seen == [venv_python]


def test_the_pytest_probe_still_finds_a_python_from_a_relative_path_entry(tmp_path, monkeypatch):
    # CodeRabbit on PR 447: a PATH entry like "." makes which() answer with a relative path, which the probe,
    # running from its own empty temp folder, would not find. The path is made absolute first.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(bite.shutil, "which", lambda name: str(Path(".") / "python"))
    assert bite.on_path("python") == str(tmp_path / "python")
