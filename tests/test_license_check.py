"""Offline checks for .github/license_check.py: made-up data, no network."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "license_check", Path(__file__).resolve().parent.parent / ".github" / "license_check.py")
assert spec is not None and spec.loader is not None
lc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lc)


def test_everything_allowed_means_nothing_to_report():
    bad, unknown = lc.judge({"a": "MIT", "b": "Apache-2.0"})
    assert bad == []
    assert unknown == []

def test_a_license_not_on_the_list_is_reported_by_package_name():
    bad, unknown = lc.judge({"a": "MIT", "b": "GPL-3.0"})
    assert bad == ["b"]
    assert unknown == []


def test_a_missing_license_is_unknown_not_bad():
    bad, unknown = lc.judge({"a": None, "b": ""})
    assert bad == []
    assert unknown == ["a", "b"]


def test_license_names_are_compared_without_caring_about_case():
    bad, unknown = lc.judge({"a": "mit"})
    assert bad == []
    assert unknown == []


def test_or_passes_when_any_option_is_allowed():
    bad, unknown = lc.judge({"a": "MIT OR GPL-3.0"})
    assert bad == []


def test_and_needs_every_part_allowed():
    bad, unknown = lc.judge({"a": "MIT AND GPL-3.0"})
    assert bad == ["a"]
