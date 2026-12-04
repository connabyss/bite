"""Coverage-guided fuzzer for the worker's command filter (Atheris, Google's libFuzzer for Python).

The paid step's worker may only run commands that bite.command_ok() lets through, so that filter is Bite's
main security line (SECURITY.md). This feeds it random commands, half raw text and half built from real shell
pieces (rm, curl, quotes, pipes, ../, key.txt ...), keeps the inputs that reach new code, and checks:

  - command_ok, split_commands, unquoted, uses_program and is_secret never raise on any text
  - a command it lets through never has a redirect, heredoc or command substitution, never names a secret
    file, and has no dangerous word outside quotes

Any break prints the input. Not run by pytest (the file name doesn't start with test_).

    pip install atheris
    python tests/fuzz_atheris.py -max_total_time=120      (any libFuzzer flag works; a find exits non-zero)
"""
import pathlib
import sys
import tempfile

import atheris

KIT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT))

with atheris.instrument_imports():
    import bite

PIECES = ["ls", "cat", "grep -rn x .", "python -m pytest", "git log", "git push", "git -c x=y log", "rm -rf /",
          "curl http://x", "find . -delete", "echo", "key.txt", ".env", ".ENV.local", "../", "/etc/passwd", "~",
          "$HOME", "${X}", "$(id)", "`id`", ">", ">>", "<<EOF", "|", "||", "&&", ";", "\n", "'", '"', "\\", " ",
          "--output=x", "-O", "for f in *; do cat $f; done", "if true; then ls; fi", "sort -o x", "/proc/self",
          "/dev/tcp/1/2", "timeout 5s", "cd ..", "cd sub", "C:\\Windows", "%USERPROFILE%", "format", "\t"]


def make_config():
    project = pathlib.Path(tempfile.mkdtemp(prefix="bite_fuzz_"))
    (project / "sub").mkdir()
    ini = project / "fuzz.ini"
    ini.write_text(f"[bite]\nproject_folder = {project}\nallowed_programs = python, pytest\n", encoding="utf-8")
    return bite.Config(ini)


CFG = make_config()


def one_input(data):
    fdp = atheris.FuzzedDataProvider(data)
    if fdp.ConsumeBool():
        cmd = fdp.ConsumeUnicodeNoSurrogates(300)
    else:
        cmd = " ".join(PIECES[fdp.ConsumeIntInRange(0, len(PIECES) - 1)] for _ in range(fdp.ConsumeIntInRange(1, 12)))
    bite.split_commands(cmd)
    bite.unquoted(cmd)
    bite.uses_program(cmd)
    bite.is_secret(cmd, CFG)
    if bite.command_ok(cmd, CFG):
        low = cmd.lower()
        assert not any(t in cmd for t in ("<<", ">", "`", "$(")), f"let through a redirect or substitution: {cmd!r}"
        assert not any(s in low for s in CFG.secrets), f"let through a secret file name: {cmd!r}"
        assert not bite.DANGER.search(bite.unquoted(cmd)), f"let through a dangerous word: {cmd!r}"


def main():
    atheris.Setup(sys.argv, one_input)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
