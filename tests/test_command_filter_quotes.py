"""The worker's command filter reads quotes the way the shell does. No network."""

import sys
from pathlib import Path

KIT = Path(__file__).parent.parent
sys.path.insert(0, str(KIT))

import bite  # noqa: E402


def cfg(tmp_path):
    ini = tmp_path / "f.ini"
    ini.write_text(f"[bite]\nproject_folder = {tmp_path}\n", encoding="utf-8")
    return bite.Config(ini)


def test_a_quote_inside_an_option_hides_nothing(tmp_path):
    # Found by CodeRabbit on PR 321: the shell reads -de"lete" as -delete, and "-o" as -o.
    c = cfg(tmp_path)
    for cmd in ['find . -de"lete"', 'find . -"delete"', "find . -de''lete", 'sort "-o" x y', "sort -'o' x y",
                'find . "-de"lete']:
        assert not bite.command_ok(cmd, c), cmd


def test_quoted_search_words_still_pass(tmp_path):
    c = cfg(tmp_path)
    for cmd in ['grep -rn "rm" .', "grep -n 'curl' notes.txt", 'echo "format"', "find . -name '*.py'"]:
        assert bite.command_ok(cmd, c), cmd


def test_a_path_too_long_to_look_up_is_refused_not_a_crash(tmp_path):
    # Found by tests/fuzz_atheris.py: Path.exists() raised "File name too long" out of the filter.
    ok = bite.command_ok("cat /" + "x" * 5000, cfg(tmp_path))  # must not raise
    if not bite.WINDOWS:  # Windows may answer "no such file" instead, which makes it a harmless search word
        assert ok is False
