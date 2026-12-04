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
