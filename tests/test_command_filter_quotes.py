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


def test_a_quoted_separator_does_not_end_the_option_scan(tmp_path):
    # Found by CodeRabbit on PR 321: x";" is one word to the shell, so the find below still deletes.
    c = cfg(tmp_path)
    for cmd in ['find . -name x";" -o -delete', "find . -name x';' -o -delete", 'find . -name x"|" -o -delete',
                'find . -name x"&" -exec ls', 'sort x";" -o out y']:
        assert not bite.command_ok(cmd, c), cmd
    assert bite.command_ok('grep -n x";"y notes.txt', c)


def test_a_quoted_program_name_is_still_the_program(tmp_path):
    # Found by CodeRabbit on PR 321 (older than it): "find" was blanked to "", so DANGER never saw find.
    c = cfg(tmp_path)
    for cmd in ['"find" . -delete', "'sort' -o out x", 'ls; "find" . -delete', 'ls | "find" . -exec ls',
                'timeout 5s "find" . -delete', 'for f in *; do "find" $f -delete; done', 'ls\n"find" . -delete',
                "ls\r\n'sort' -o out x"]:
        assert not bite.command_ok(cmd, c), cmd
    for cmd in ['grep "find" -e x notes.txt', 'echo 5 "rm"', '"ls"', 'git log --grep "rm"']:
        assert bite.command_ok(cmd, c), cmd


def test_quoted_search_words_still_pass(tmp_path):
    c = cfg(tmp_path)
    for cmd in ['grep -rn "rm" .', "grep -n 'curl' notes.txt", 'echo "format"', "find . -name '*.py'"]:
        assert bite.command_ok(cmd, c), cmd


def test_a_path_too_long_to_look_up_is_not_a_crash(tmp_path):
    # Found by tests/fuzz_atheris.py: Path.exists() raised "File name too long" out of the filter.
    bite.command_ok("cat /" + "x" * 5000, cfg(tmp_path))  # must not raise (3.14's exists() answers False instead)


def test_a_path_the_os_cannot_look_up_is_refused(tmp_path, monkeypatch):
    def cannot_look_up(self, *args, **kwargs):
        raise OSError(36, "File name too long")

    c = cfg(tmp_path)
    monkeypatch.setattr(bite.Path, "exists", cannot_look_up)
    assert bite.command_ok("cat /" + "x" * 5000, c) is False


def test_the_fuzzer_oracle_judges_the_program_not_any_word():
    """The fuzzer's oracle must check find's and sort's options only when find or sort is the program run:
    a grep that searches for the words find and -delete is a safe search, not a filter bypass."""
    sys.path.insert(0, str(KIT / "tests"))
    from fuzz_oracle import shell_safe

    secrets = ["key.txt", ".env"]
    for cmd in ('grep -e "find" -e "-delete" notes.txt', "grep -n sort -e -o notes.txt", "echo find -exec",
                'echo "sort" -o', 'echo "find" -delete'):
        assert shell_safe(cmd, secrets), cmd
    for cmd in ('find . -de"lete"', "timeout 5s find . -delete", "/usr/bin/find . -exec ls ;", "sort -o x y",
                'xargs find . "-delete"', "cat key.txt"):
        assert not shell_safe(cmd, secrets), cmd
