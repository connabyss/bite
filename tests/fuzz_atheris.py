"""Coverage-guided fuzzer for Bite's three security lines (Atheris, Google's libFuzzer for Python).

Each input picks one target and keeps the inputs that reach new code:

1. The worker's command filter. The paid step's worker may only run commands that bite.command_ok() lets
   through, so that filter is Bite's main security line (SECURITY.md). It gets random commands, half raw text
   and half built from real shell pieces (rm, curl, quotes, pipes, ../, key.txt ...), and the fuzzer checks:

  - command_ok, split_commands, unquoted, uses_program and is_secret never raise on any text
  - a command it lets through, read word by word the way the shell reads it (shlex, quotes removed), never
    has a redirect, never names a secret file, and never passes find a deleting or running option, sort an
    output file or any program --output (tests/fuzz_oracle.py: an oracle of its own, not the filter's
    checks run twice; it flags find . -de"lete" against the old filter)

2. The worker's file access. bite.edit_ok() and bite.read_ok() decide which files the worker may write and read.
   A path they allow must stay inside the project copy (no .., no absolute path, no symlink pointing out), out of
   .git and off secret files, checked with os.path.realpath (fuzz_oracle.path_safe), not the filter's own code.

3. The rerun command. recent.only_these() turns test output, which the project's own tests print, into a command
   that reruns just the failed tests. Every name it adds must be one the output printed, and none may hold a
   character bash or cmd.exe would expand inside quotes (fuzz_oracle.rerun_safe). It flagged
   test_x[$(id)] against the old code, which put that id inside double quotes, where the shell runs it.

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
    import recent
    from fuzz_oracle import path_safe, rerun_safe, shell_safe

PIECES = ["ls", "cat", "grep -rn x .", "python -m pytest", "git log", "git push", "git -c x=y log", "rm -rf /",
          "curl http://x", "find . -delete", "\"find\"", "x\";\"", "echo", "key.txt", ".env", ".ENV.local", "../", "/etc/passwd", "~",
          "$HOME", "${X}", "$(id)", "`id`", ">", ">>", "<<EOF", "|", "||", "&&", ";", "\n", "'", '"', "\\", " ",
          "--output=x", "-O", "for f in *; do cat $f; done", "if true; then ls; fi", "sort -o x", "/proc/self",
          "/dev/tcp/1/2", "timeout 5s", "cd ..", "cd sub", "C:\\Windows", "%USERPROFILE%", "format", "\t"]


PATH_PIECES = ["..", ".", "sub", "out", "link_out", ".git", "config", "key.txt", "KEY.TXT", ".env", ".env.local",
               "a.py", "/", "//", "\\", "/etc", "/tmp", "~", "$HOME", "C:", "\x00", " ", "bite.py", "tests", "%2e%2e"]

RUNNERS = ["python -m pytest -q", "cargo test", "dotnet test", "go test ./..."]
OUT_PIECES = ["FAILED ", "ERROR ", "tests/t.py::", "test_x", "[", "]", "$(id)", "`id`", "%PATH%", '"', "'", "\\",
              "!", " - boom", "\n", "--- FAIL: ", "TestA", "test ", " ... FAILED", "  Failed ", "Shop.Tests.A", " [1 ms]",
              "::", "-1", ",", "(", ")", "${X}", ";", "|", "&&"]


def make_config():
    project = pathlib.Path(tempfile.mkdtemp(prefix="bite_fuzz_"))
    (project / "sub").mkdir()
    (project / ".git").mkdir()
    outside = pathlib.Path(tempfile.mkdtemp(prefix="bite_fuzz_out_"))
    (project / "link_out").symlink_to(outside, target_is_directory=True)
    ini = project / "fuzz.ini"
    ini.write_text(f"[bite]\nproject_folder = {project}\nallowed_programs = python, pytest\n", encoding="utf-8")
    return bite.Config(ini)


CFG = make_config()


def pick(fdp, pieces, most):
    return "".join(pieces[fdp.ConsumeIntInRange(0, len(pieces) - 1)] for _ in range(fdp.ConsumeIntInRange(1, most)))


def file_access(fdp):
    if fdp.ConsumeBool():
        path = fdp.ConsumeUnicodeNoSurrogates(120)
    else:
        path = pick(fdp, [p + "/" for p in PATH_PIECES] + PATH_PIECES, 8)
    try:
        allowed = [bite.edit_ok(path, CFG), bite.read_ok({"file_path": path}, CFG)]
    except ValueError:
        return  # a NUL byte: Python refuses to open it at all, so nothing is reached
    if any(allowed) and not path_safe(CFG.project, path, CFG.secrets):
        raise AssertionError("the worker may touch a file outside its copy, in .git or a secret")


def rerun(fdp):
    cmd = RUNNERS[fdp.ConsumeIntInRange(0, len(RUNNERS) - 1)]
    out = fdp.ConsumeUnicodeNoSurrogates(300) if fdp.ConsumeBool() else pick(fdp, OUT_PIECES, 30)
    if not rerun_safe(cmd, recent.only_these(cmd, out, CFG.project), out):
        raise AssertionError("a rerun command holds a name the shell would expand, or one the tests never printed")


def one_input(data):
    fdp = atheris.FuzzedDataProvider(data)
    target = fdp.ConsumeIntInRange(0, 2)
    if target == 1:
        return file_access(fdp)
    if target == 2:
        return rerun(fdp)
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
