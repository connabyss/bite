"""Coverage-guided fuzzer for the worker's command filter (Atheris, Google's libFuzzer for Python).

The paid step's worker may only run commands that bite.command_ok() lets through, so that filter is Bite's
main security line (SECURITY.md). This feeds it random commands, half raw text and half built from real shell
pieces (rm, curl, quotes, pipes, ../, key.txt ...), keeps the inputs that reach new code, and checks:

  - command_ok, split_commands, unquoted, uses_program and is_secret never raise on any text
  - a command it lets through, read word by word the way the shell reads it (shlex, quotes removed), never
    has a redirect, never names a secret file, and never passes find a deleting or running option, sort an
    output file or any program --output (tests/fuzz_oracle.py: an oracle of its own, not the filter's
    checks run twice; it flags find . -de"lete" against the old filter)

A break raises with no command in the message, so CI logs don't spell out a way past the filter
(SECURITY.md). Not run by pytest (the file name doesn't start with test_).

    pip install atheris
    python tests/fuzz_atheris.py -max_total_time=120      (any libFuzzer flag works; a find exits non-zero)
"""
import pathlib
import sys
import tempfile

import atheris

KIT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT))
sys.path.insert(0, str(KIT / "tests"))

with atheris.instrument_imports():
    import bite
    from fuzz_oracle import shell_safe

PIECES = ["ls", "cat", "grep -rn x .", "python -m pytest", "git log", "git push", "git -c x=y log", "rm -rf /",
          "curl http://x", "find . -delete", "\"find\"", "x\";\"", "echo", "key.txt", ".env", ".ENV.local", "../", "/etc/passwd", "~",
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
    if bite.command_ok(cmd, CFG) and not shell_safe(cmd, CFG.secrets):
        raise AssertionError("the filter let through a command the shell would read as unsafe")


def main():
    atheris.Setup(sys.argv, one_input)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
