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
    if name:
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


def test_a_classifier_not_on_the_list_is_bad_not_unknown():
    for name in ("OSI Approved :: GNU General Public License v3 (GPLv3)", "Other/Proprietary License"):
        found = lc.installed_licenses([fake_dist("a", classifiers=["License :: " + name])])
        assert lc.judge(found) == (["a"], [])


def test_an_allowed_classifier_does_not_hide_a_bad_one():
    mit = "License :: OSI Approved :: MIT License"
    gpl = "License :: OSI Approved :: GNU General Public License v2 or later (GPLv2+)"
    for classifiers in ([mit, gpl], [gpl, mit]):
        found = lc.installed_licenses([fake_dist("a", classifiers=classifiers)])
        assert lc.judge(found) == (["a"], [])


def test_bsd_and_mozilla_classifiers_are_allowed():
    found = lc.installed_licenses([
        fake_dist("a", classifiers=["License :: OSI Approved :: BSD License"]),
        fake_dist("b", classifiers=["License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)"]),
    ])
    assert found == {"a": "BSD", "b": "MPL-2.0"}
    assert lc.judge(found) == ([], [])


def test_bsd_and_mozilla_names_in_the_license_field_are_allowed():
    assert lc.judge({"a": "BSD", "b": "BSD License", "c": "MPL 2.0"}) == ([], [])


def test_a_classifier_that_names_no_license_is_unknown():
    found = lc.installed_licenses([fake_dist("a", classifiers=["License :: OSI Approved"])])
    assert found == {"a": None}


def test_parentheses_pass_when_what_is_inside_is_allowed():
    for expr in ("(MIT)", "(MIT OR Apache-2.0)", "(MIT OR GPL-3.0) AND BSD-3-Clause",
                 "MIT AND (ISC OR (GPL-3.0 AND MIT))"):
        assert lc.is_allowed(expr), expr


def test_parentheses_do_not_let_a_bad_license_through():
    for expr in ("(GPL-3.0)", "(MIT AND GPL-3.0)", "(MIT OR ISC) AND GPL-3.0", "GPL-3.0 AND (GPL-3.0 OR MIT)",
                 "(MIT OR GPL-3.0", "()"):
        assert not lc.is_allowed(expr), expr


def test_a_name_with_its_own_parentheses_still_works_inside_an_expression():
    assert lc.is_allowed("ISC License (ISCL) AND (MIT OR GPL-3.0)")


def test_an_expression_split_over_lines_is_understood():
    assert lc.is_allowed("MIT\n  OR GPL-3.0")


def test_an_empty_side_of_an_expression_is_not_allowed():
    assert not lc.is_allowed("GPL-3.0 OR ")
    assert not lc.is_allowed("GPL-3.0 OR  AND ")


def test_more_spellings_get_their_standard_name():
    spellings = {
        "Apache License, Version 2.0": "Apache-2.0", "Apache 2": "Apache-2.0", "The MIT License": "MIT",
        "The MIT License (MIT)": "MIT", "BSD 2-Clause": "BSD-2-Clause", "BSD 3-Clause": "BSD-3-Clause",
        "3-Clause BSD License": "BSD-3-Clause", "New BSD": "BSD-3-Clause", "PSF": "PSF-2.0",
    }
    for spelling, name in spellings.items():
        assert lc.installed_licenses([fake_dist("a", spelling)]) == {"a": name}


def test_every_spelling_points_to_an_allowed_license():
    for spelling, name in lc.ALIASES.items():
        assert spelling == spelling.lower()
        assert name in lc.ALLOWED


def test_a_whole_gnu_license_text_is_bad_even_with_an_mit_classifier():
    texts = [
        "GNU GENERAL PUBLIC LICENSE\n   Version 3, 29 June 2007\n" + "Everyone is permitted to copy. " * 20,
        "GNU LESSER GENERAL PUBLIC LICENSE\n   Version 3, 29 June 2007\n" + "Everyone is permitted to copy. " * 20,
        "Copyright (C) 2020 Someone\n\nThis program is free software: you can redistribute it and/or modify\n"
        "it under the terms of the GNU Affero General\nPublic License as published by the Free Software Foundation.",
    ]
    for text in texts:
        for classifiers in ([], ["License :: OSI Approved :: MIT License"]):
            meta = {"expression": None, "license": text, "classifiers": classifiers}
            assert lc.judge({"a": lc.license_from_metadata(meta)}) == (["a"], []), text


def test_a_text_that_mentions_the_gpl_further_down_still_uses_the_classifier():
    text = "Mozilla Public License Version 2.0 " + "Definitions. " * 100 + "means the GNU General Public License"
    meta = {"expression": None, "license": text,
            "classifiers": ["License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)"]}
    assert lc.license_from_metadata(meta) == "MPL-2.0"


def test_packages_without_a_name_are_each_reported():
    found = lc.installed_licenses([fake_dist(None, "GPL-3.0"), fake_dist(None), fake_dist("a", "MIT")])
    bad, unknown = lc.judge(found)
    assert bad == ["package 1 (no name)"]
    assert unknown == ["package 2 (no name)"]
    text = lc.build_report(found, bad, unknown)
    assert "package 1 (no name) (GPL-3.0)" in text
    assert "package 2 (no name)" in text


def test_an_empty_side_or_a_stray_operator_is_never_allowed():
    # CodeRabbit on bite PR 455 (thanks to mohamednabel91 for the robot): "MIT OR " read as allowed
    for expr in ("MIT OR ", "OR MIT", "MIT AND", "MIT OR OR ISC", "(MIT) ISC)", ""):
        assert not lc.is_allowed(expr), expr


def test_parentheses_need_no_spaces_around_them():
    assert lc.is_allowed("(MIT)OR(Apache-2.0)")
    assert lc.is_allowed("(MIT OR ISC)AND(BSD-3-Clause)")
    assert not lc.is_allowed("(MIT)AND(GPL-3.0)")


def test_a_short_license_field_never_hides_a_classifier_that_disagrees():
    meta = {"license": "MIT", "classifiers": ["License :: OSI Approved :: GNU General Public License v3 (GPLv3)"]}
    assert not lc.is_allowed(lc.license_from_metadata(meta))
    same = {"license": "MIT", "classifiers": ["License :: OSI Approved :: MIT License"]}
    assert lc.license_from_metadata(same) == "MIT" and lc.is_allowed(lc.license_from_metadata(same))


def test_a_switched_off_run_leaves_no_old_badge_behind(tmp_path, monkeypatch):
    badge = tmp_path / "licenses-badge.json"
    badge.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("LICENSE_CHECK_OFF", "true")
    assert lc.main(["--badge", str(badge)]) == 0 and not badge.exists()


def test_a_compound_license_field_still_needs_the_classifier_allowed():
    # CodeRabbit on PR 456: unwrapped, "(MIT)OR(Apache-2.0) AND (Other/Proprietary License)" read as MIT OR (...)
    meta = {"license": "(MIT)OR(Apache-2.0)", "classifiers": ["License :: Other/Proprietary License"]}
    assert not lc.is_allowed(lc.license_from_metadata(meta))


def test_a_name_with_parentheses_keeps_its_boundary_next_to_an_operator():
    assert lc.is_allowed("ISC License (ISCL)OR(MIT)")
    assert not lc.is_allowed("ISC License (ISCL)AND(GPL-3.0)")


def test_each_source_is_judged_alone_so_none_can_borrow_another_ones_parentheses():
    # CodeRabbit on PR 456, round 2: joined text was parsed as one expression
    meta = {"license": "MIT) OR (GPL-3.0", "classifiers": ["License :: Other/Proprietary License"]}
    assert not lc.is_allowed(lc.license_from_metadata(meta))
    unspaced = {"classifiers": ["License :: MIT OR(GPL-3.0)", "License :: OSI Approved :: MIT License"]}
    assert not lc.is_allowed(lc.license_from_metadata(unspaced))  # a classifier is one name, never an expression
    fine = {"classifiers": ["License :: OSI Approved :: MIT License", "License :: OSI Approved :: BSD License"]}
    assert lc.is_allowed(lc.license_from_metadata(fine))


def test_an_alias_glued_to_an_operator_is_not_that_name():
    assert not lc.is_allowed("GPL-3.0 ORISC License (ISCL)")
