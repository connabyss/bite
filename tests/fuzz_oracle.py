"""The fuzzer's own check of a command (tests/fuzz_atheris.py), kept apart so pytest can test it without atheris.

It reads each segment word by word the way the shell does (shlex, quotes removed) instead of running the
filter's checks twice, so a quote trick that fools the filter doesn't fool it.
"""
import re
import shlex

import bite

FIND_BAD = {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls"}
LAUNCHERS = {"do", "then", "else", "timeout", "xargs", "env", "nice", "nohup", "command", "exec", "sudo"}


def program(words):
    """The word the shell runs: skip loop and launcher words (timeout 5s, xargs ...) and take the basename."""
    i = 0
    while i < len(words) and (words[i].lower() in LAUNCHERS or re.match(r"^\d+[smh]?$", words[i])):
        i += 1
    return words[i].replace("\\", "/").rsplit("/", 1)[-1].lower() if i < len(words) else ""


def shell_safe(cmd, secrets):
    """False if the shell would read cmd as a redirect, a secret file, find deleting or running something,
    sort writing a file, or any --output."""
    if any(t in cmd for t in ("<<", ">", "`", "$(")):
        return False
    for seg in bite.split_commands(cmd):
        try:
            words = shlex.split(seg, posix=True)
        except ValueError:
            continue  # the filter refuses what shlex can't read; nothing to check
        low = [w.lower() for w in words]
        if any(any(w == s or w.startswith(s + ".") or w.endswith("/" + s) for s in secrets) for w in low):
            return False
        prog = program(words)
        if prog in ("find", "find.exe") and FIND_BAD & set(low):
            return False
        if prog in ("sort", "sort.exe") and any(w.startswith("-") and not w.startswith("--") and "o" in w[1:]
                                                for w in words):
            return False
        if any(w.startswith("--output") for w in low):
            return False
    return True


def path_safe(project, file_path, secrets):
    """False if file_path, opened from inside project, would land outside it (.., an absolute path, a symlink that
    points out), inside .git, or on a secret file. Uses os.path.realpath, not the filter's Path.resolve()."""
    import os
    root = os.path.realpath(project)
    target = os.path.realpath(os.path.join(root, file_path))
    if os.path.commonpath([root, target]) != root:
        return False
    rel = os.path.relpath(target, root).lower().split(os.sep)  # on Linux a backslash is part of a name
    if ".git" in rel:
        return False
    return not any(rel[-1] == s or rel[-1].startswith(s + ".") for s in secrets if "*" not in s and "?" not in s)


def printed(out):
    """Every whole test name the output reports as failed, read line by line with looser patterns of the oracle's own
    (not recent.py's, so a name they cut short isn't on this list): pytest "FAILED id - message" (the id runs to
    " - "), cargo "test name ... FAILED", go "--- FAIL: Name/sub" (the parent test) and dotnet "Failed Name [1 ms]"."""
    names = set()
    for line in out.splitlines():
        # the id ends before the spaces of " - msg", but the test's [param] part (after ::) is whole even if it holds " - "
        if m := re.match(r"(?:FAILED|ERROR) (\S*?::[^\s\[]*\[.*?\]|.+?)\s*(?: - .*)?$", line):
            names.add(m.group(1))
        elif m := re.match(r"test (.+) \.\.\. FAILED$", line):
            names.add(m.group(1))
        elif m := re.match(r"\s*--- FAIL: (\w+)", line):  # a Go test's name is a Go identifier; /sub is its subtest
            names.add(m.group(1))
        elif m := re.match(r"\s*Failed (.+?) \[", line):
            names.add(m.group(1))
    return names


SHELL_READS = set("$`\\%!\"'")  # inside "..." bash expands $ ` \ (and ! interactively); cmd.exe expands %


def rerun_safe(cmd, rerun, out):
    """False if the rerun command Bite built from test output (recent.only_these) has a word the shell would
    expand or that breaks the quoting, or a test name the output never printed."""
    if not rerun:
        return True
    if cmd.startswith("go test") and rerun.startswith("go test -run "):
        try:
            words = shlex.split(rerun, posix=True)
        except ValueError:
            return False
        names = words[3].removeprefix("^(").removesuffix(")$").split("|")
        return (" ".join(words[:2] + words[4:]) == cmd and '"' + words[3] + '"' in rerun
                and all(re.fullmatch(r"\w+", n) and n in printed(out) for n in names))
    if not rerun.startswith(cmd):
        return False
    try:
        added = shlex.split(rerun[len(cmd):], posix=True)
    except ValueError:
        return False
    raw = rerun[len(cmd):]
    for w in added:
        if w.startswith("-") or w == "--":
            continue  # cargo's --exact and --, dotnet's --filter: Bite's own words
        if w.startswith("FullyQualifiedName="):
            names = [x.split("=", 1)[1] for x in w.split("|")]
        else:
            names = [w]
        if any(n not in printed(out) for n in names):
            return False
    return not (SHELL_READS & set(raw.replace('"', "")))
