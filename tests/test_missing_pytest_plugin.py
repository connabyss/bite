"""A test command that asks for a pytest plugin that isn't installed (-n auto without pytest-xdist) is named as a
missing install, not as "pytest was given options it doesn't know" and "fix the tests first"."""
import sys
from pathlib import Path

import bite

ERR = ("ERROR: usage: python -m pytest [options] [file_or_dir] [file_or_dir] [...]\n"
       "python -m pytest: error: unrecognized arguments: -n\n  inifile: /p/pyproject.toml\n  rootdir: /p\n")


def test_unknown_dash_n_names_pytest_xdist():
    why = bite.exit_why("python -m pytest -q -n auto", 4, ERR)
    assert "pytest-xdist" in why and "python -m pip install pytest-xdist" in why and "(exit 4)" in why


def test_install_line_uses_the_python_that_runs_the_tests():
    why = bite.exit_why('"/opt/env/bin/python" -m pytest -q -n auto', 4, ERR)
    assert '"/opt/env/bin/python" -m pip install pytest-xdist' in why
    bare = bite.exit_why("pytest -n auto", 4, ERR)
    assert "python -m pip install pytest-xdist in the test environment" in bare


def test_cov_names_pytest_cov_and_flag_with_value():
    why = bite.exit_why("pytest --cov=x", 4, "pytest: error: unrecognized arguments: --cov=x --cov-report=term\n")
    assert "pip install pytest-cov" in why


def test_unknown_option_without_a_known_plugin_keeps_the_old_words():
    why = bite.exit_why("pytest --frobnicate", 4, "pytest: error: unrecognized arguments: --frobnicate\n")
    assert why == "pytest was given options it doesn't know (exit 4)"


def test_run_tests_says_install_when_xdist_is_missing(tmp_path):
    (tmp_path / "test_ok.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    py = Path(sys.executable).as_posix()
    # a plugin flag no install of pytest knows, mapped like -n is: proves run_tests passes the output through
    (tmp_path / "b.ini").write_text(f'[bite]\ntest_command = "{py}" -m pytest -q -p no:cacheprovider -p no:xdist -n 2\n',
                                    encoding="utf-8")
    got = bite.run_tests(bite.Config(tmp_path / "b.ini"), tmp_path)
    assert not got["ok"] and "pip install pytest-xdist" in got["why"], got["why"]


def test_install_line_survives_the_160_character_cut_with_a_long_python_path():
    py = '"/opt/hostedtoolcache/Python/3.10.22/x64/bin/python"'
    why = bite.exit_why(f"{py} -m pytest -q -n 2", 4, ERR)
    assert len(why) <= 160 and why.endswith("-m pip install pytest-xdist (exit 4)"), why
