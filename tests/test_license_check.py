"""Offline checks for .github/license_check.py: made-up data, no network."""
import importlib.util
import json
from email.message import Message
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "license_check", Path(__file__).resolve().parent.parent / ".github" / "license_check.py")
assert spec is not None and spec.loader is not None
lc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lc)


def fake_dist(name, license=None, classifiers=()):
    msg = Message()
    msg["Name"] = name
    if license:
        msg["License"] = license
    for c in classifiers:
        msg["Classifier"] = c
    return type("Dist", (), {"metadata": msg})()


def test_installed_licenses_reads_each_package():
    dists = [
        fake_dist("alpha", "MIT"),
        fake_dist("beta", classifiers=["License :: OSI Approved :: ISC License (ISCL)"]),
    ]
    assert lc.installed_licenses(dists) == {"alpha": "MIT", "beta": "ISC"}


def test_a_package_without_license_info_maps_to_none():
    assert lc.installed_licenses([fake_dist("gamma")]) == {"gamma": None}


def test_the_word_unknown_is_not_a_license():
    meta = {"expression": None, "license": "UNKNOWN", "classifiers": []}
    assert lc.license_from_metadata(meta) is None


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


def test_the_license_expression_field_wins():
    meta = {"expression": "Apache-2.0", "license": "MIT", "classifiers": []}
    assert lc.license_from_metadata(meta) == "Apache-2.0"


def test_the_license_field_is_used_when_there_is_no_expression():
    meta = {"expression": None, "license": "MIT", "classifiers": []}
    assert lc.license_from_metadata(meta) == "MIT"


def test_a_whole_license_text_is_ignored_and_the_classifier_is_used():
    meta = {"expression": None, "license": "Permission is hereby granted, free of charge, to any person " * 5,
            "classifiers": ["License :: OSI Approved :: MIT License"]}
    assert lc.license_from_metadata(meta) == "MIT"


def test_no_license_information_gives_none():
    meta = {"expression": None, "license": None, "classifiers": []}
    assert lc.license_from_metadata(meta) is None


def test_common_spellings_of_allowed_licenses_are_understood():
    found = {"a": "Apache 2.0", "b": "MIT License", "c": "Apache Software License"}
    bad, unknown = lc.judge(found)
    assert bad == []
    assert unknown == []


def test_exit_code_fails_only_for_a_bad_license():
    assert lc.exit_code(["b"], []) == 1
    assert lc.exit_code([], ["c"]) == 0
    assert lc.exit_code([], []) == 0


def test_the_report_names_each_bad_package_with_its_license():
    found = {"a": "MIT", "b": "GPL-3.0"}
    text = lc.build_report(found, ["b"], [])
    assert "b (GPL-3.0)" in text
    assert "a (MIT)" not in text


def test_the_report_asks_for_a_manual_look_at_unknown_licenses():
    found = {"a": "MIT", "c": None}
    text = lc.build_report(found, [], ["c"])
    assert "c" in text
    assert "by hand" in text


def test_a_clean_report_says_how_many_packages_were_checked():
    found = {"a": "MIT", "b": "Apache-2.0"}
    text = lc.build_report(found, [], [])
    assert "2 dependencies" in text


def test_the_badge_lists_each_license_once_in_order():
    data = lc.badge_data({"a": "MIT", "b": "Apache-2.0", "c": "MIT"}, [], [])
    assert data == {"schemaVersion": 1, "label": "licenses", "message": "Apache-2.0, MIT", "color": "green"}


def test_the_badge_is_red_for_a_bad_license():
    assert lc.badge_data({"a": "GPL-3.0"}, ["a"], [])["color"] == "red"


def test_the_badge_is_yellow_when_a_license_is_unknown():
    data = lc.badge_data({"a": "MIT", "b": None}, [], ["b"])
    assert data["color"] == "yellow"
    assert data["message"] == "MIT"


def test_the_badge_says_none_when_there_are_no_licenses():
    assert lc.badge_data({}, [], [])["message"] == "none"


def test_write_badge_writes_the_json_to_the_given_path(tmp_path):
    out = tmp_path / "badge.json"
    lc.write_badge(out, {"schemaVersion": 1, "label": "licenses", "message": "MIT", "color": "green"})
    assert json.loads(out.read_text(encoding="utf-8"))["message"] == "MIT"


def test_the_off_switch_does_nothing(monkeypatch, capsys):
    def boom():
        raise AssertionError("must not run when the check is off")

    monkeypatch.setenv("LICENSE_CHECK_OFF", "true")
    monkeypatch.setattr(lc, "installed_licenses", boom)
    assert lc.main([]) == 0
    assert "LICENSE_CHECK_OFF is true" in capsys.readouterr().out


def test_a_clean_run_prints_the_report_and_returns_zero(monkeypatch, capsys):
    monkeypatch.delenv("LICENSE_CHECK_OFF", raising=False)
    monkeypatch.setattr(lc, "installed_licenses", lambda: {"a": "MIT", "b": "ISC"})
    assert lc.main([]) == 0
    assert "2 dependencies" in capsys.readouterr().out


def test_a_bad_license_makes_the_run_fail(monkeypatch):
    monkeypatch.delenv("LICENSE_CHECK_OFF", raising=False)
    monkeypatch.setattr(lc, "installed_licenses", lambda: {"b": "GPL-3.0"})
    assert lc.main([]) == 1


def test_the_badge_argument_writes_the_file(monkeypatch, tmp_path):
    monkeypatch.delenv("LICENSE_CHECK_OFF", raising=False)
    monkeypatch.setattr(lc, "installed_licenses", lambda: {"a": "MIT"})
    out = tmp_path / "badge.json"
    assert lc.main(["--badge", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["message"] == "MIT"


def test_a_license_field_spelling_is_turned_into_the_standard_name():
    meta = {"expression": None, "license": "Apache 2.0", "classifiers": []}
    assert lc.license_from_metadata(meta) == "Apache-2.0"
