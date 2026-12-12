"""Trawl teammate: a local model helping on connabyss/trawl, the same way pf_teammate.py helps on Past Forever.

The model is the one Night Clerk already runs (gpt-oss-20b in LM Studio), given Trawl's own docs (README, SPEC,
STDLIB) from a fresh copy of the repo. There is no Trawl fine-tune: on 32 fresh Trawl tasks it wrote a program that
printed the exact right answer 23-24 times with the docs, and 27 times when it was shown the engine's error once and
tried again, which is what this bot does. Without the docs it got 1.

Questions are invite-only, so contributors aren't buried in bots: a comment with a line starting /trawl
(say "/trawl how do I count primes below 1000?"), or the trawl-bot label on an issue or PR. Pull requests from people
other than CH that change examples/**.trawl get the check without an invite. One comment per issue or PR, edited
in place. Free to run (no paid AI).
- on an issue: the model writes a small program that shows the answer. It is posted only if it runs on
  `python -m trawl run` and prints something, and the comment shows what Trawl printed.
- on a PR: each changed example is run and the comment lists what it printed. If one stops with an error, the
  model may suggest a fix, and the fix is only shown if it runs. An example that takes over a minute is named as
  not checked (some are real searches), never reported as broken. PRs that change the interpreter (trawl/) are
  skipped, since main's Trawl can't judge them.

Hard rules: anything it can't run, it doesn't post. It never approves, merges or closes (Night Clerk's write_allowed
refuses those anyway). At most MAX_PER_DAY comments a day. Every comment says it is the local Trawl bot. Off switch:
a file named TRAWL_BOT_OFF next to this one, or jobs.trawl_teammate false.

  python trawl_teammate.py pr 61                       print what it would say on pull request 61
  python trawl_teammate.py issue 40 "how do I ...?"    print what it would say to that question
Both post nothing. They read GitHub with GH_TOKEN if set (gh auth token works).
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import urllib.request
from urllib.parse import quote
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = "connabyss/trawl"
OWNER = "connabyss"
MARK = "<!-- night-clerk:trawl-teammate -->"
MAX_PER_DAY = 3
MAX_EXAMPLES = 5
LABEL = "trawl-bot"
OFF = "TRAWL_BOT_OFF"
STATE = "trawl_teammate"
TIMEOUT = 60
MAX_OUTPUT = 200_000  # bytes kept from a program's stdout or stderr; past this it's stopped (memory stays bounded)
# even when invited, a question gets a program only if it's about numbers or Trawl itself ("can you confirm it's
# still open?" gets nothing, not a program that prints "yes")
TRAWL_WORDS = re.compile(r"\b(trawl|print|count|prime|digits?|sum|loop|stack|word|sweep|base|numbers?|power|"
                         r"divid\w*|divisors?|factor\w*|seabed|bury|dig|pearls?|echo|wave|fib\w*|squares?|cubes?|"
                         r"mod|gcd|totient|example|program|syntax|error|\d+)\b", re.I)
DOCS = ("README.md", "docs/SPEC.md", "docs/STDLIB.md")
SYSTEM = ("You write programs in Trawl, a small stack language for hunting patterns in the integers. "
          "Reply with only the program, in one code block.")
HEAD = "**Trawl bot** (a local model, gpt-oss-20b with Trawl's docs, running on the maintainer's PC. Not a person, and it can be wrong.)"
FOOT = ("\n\n<sub>Every program here was run on Trawl (`python -m trawl run`) before posting, and the output shown is "
        "what Trawl printed. This bot only comments: it never approves or merges. A maintainer has the final word.</sub>")


class EngineTrouble(Exception):
    """Trawl couldn't be asked at all on this PC. Never posted as a failing program."""


def is_engine(path):
    return path.startswith("trawl/")


def is_example(path):
    return path.startswith("examples/") and path.endswith(".trawl")


# ---------------------------------------------------------------- Trawl and the model

def _capped_run(cmd, cwd, timeout):
    """Run cmd; (returncode, stdout, stderr), keeping at most MAX_OUTPUT bytes of each. returncode is "slow" or
    "loud" when it was stopped for running past timeout or printing past MAX_OUTPUT."""
    p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    got, loud = {"out": b"", "err": b""}, threading.Event()

    def drain(stream, key):
        while chunk := stream.read(65536):
            room = MAX_OUTPUT - len(got[key])
            got[key] += chunk[:room]
            if len(chunk) > room:  # this chunk crossed the limit: stop the program now
                loud.set()
                p.kill()
                break
    readers = [threading.Thread(target=drain, args=(p.stdout, "out"), daemon=True),
               threading.Thread(target=drain, args=(p.stderr, "err"), daemon=True)]
    for r in readers:
        r.start()
    try:
        code = p.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
        code = "slow"
    for r in readers:
        r.join(5)
    if loud.is_set():
        code = "loud"
    text = {k: v.decode("utf-8", errors="replace") for k, v in got.items()}
    return code, text["out"], text["err"]


def run_code(clone, program, folder="examples", timeout=TIMEOUT):
    """(ok, output) for one program, run from clone/folder so its `use` lines find their neighbors. ok is None when
    it didn't finish in time or printed past MAX_OUTPUT (not a verdict on the program). A bad program is
    (False, why), never an exception."""
    where = Path(clone) / folder
    if not where.is_dir():
        where = Path(clone)
    fd, name = tempfile.mkstemp(suffix=".trawl", prefix="_bot_", dir=where)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", errors="replace") as f:
            f.write(program.strip() + "\n")
        code, stdout, stderr = _capped_run([sys.executable, "-m", "trawl", "run", name], clone, timeout)
    except OSError as e:
        raise EngineTrouble(f"couldn't start Trawl ({e})") from None
    finally:
        Path(name).unlink(missing_ok=True)
    if code == "slow":
        return None, f"didn't finish in {timeout} seconds"
    if code == "loud":
        return None, f"printed more than {MAX_OUTPUT // 1000} KB, so it was stopped"
    out = stdout.strip()
    if code:
        err = (stderr.strip() or out or f"exit {code}").replace(name, "program.trawl").replace(Path(name).name, "program.trawl")
        if "No module named trawl" in err:
            raise EngineTrouble("this copy has no trawl package")
        return False, (out + "\n" + err).strip() if out and err != out else err
    return True, out


def docs(clone):
    text = SYSTEM
    for f in DOCS:
        p = Path(clone) / f
        if p.exists():
            text += f"\n\n===== {f} =====\n" + p.read_text(encoding="utf-8", errors="replace")
    return text


def code_of(answer):
    blocks = re.findall(r"```[^\n]*\n(.*?)```", answer, re.S)
    return (blocks[-1] if blocks else answer).strip()


def ask_model(url, model, system, task, timeout=600):
    req = urllib.request.Request(url + "/chat/completions", method="POST",
                                 headers={"Content-Type": "application/json"}, data=json.dumps({
                                     "model": model, "temperature": 0, "max_tokens": 3000,
                                     "messages": [{"role": "system", "content": system},
                                                  {"role": "user", "content": task}]}).encode())
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8")
    try:
        return code_of(json.loads(raw)["choices"][0]["message"]["content"] or "")
    except (KeyError, IndexError, TypeError) as e:
        raise ValueError(f"LM Studio's answer had no message ({type(e).__name__})") from None


def write_and_check(clone, url, model, task, folder="examples"):
    """The model writes a program; if it stops with an error, it sees the error once and tries again.
    (program, ok, output) for the last try."""
    system = docs(clone)
    program = ask_model(url, model, system, task)
    ok, out = run_code(clone, program, folder)
    if ok is False:
        retry = (f"{task}\n\nYour program:\n```\n{program}\n```\nstopped with this error:\n{out[-600:]}\n"
                 "Fix it. Reply with only the program, in one code block.")
        program = ask_model(url, model, system, retry)
        ok, out = run_code(clone, program, folder)
    return program, ok, out


def fence(text):
    return "```\n" + text.replace("```", "'''") + "\n```"


def plain(text, limit=1500):
    text = re.sub(r"<!--.*?-->", "", text or "", flags=re.S)
    text = re.sub(r"```.*?```", "[code]", text, flags=re.S)
    return text.strip()[:limit]


# ---------------------------------------------------------------- what it says

def answer_body(who, program, out):
    hi = f"@{who} " if who else ""
    return (f"{MARK}\n{HEAD}\n\n{hi}Here's a small program that I think shows what you're asking about:\n\n"
            f"{fence(program)}\n\nTrawl printed:\n\n{fence(out[:1500])}\n\nIf this misses your question, "
            f"ignore me: a maintainer will answer.{FOOT}")


def pr_body(sha, results, skipped=(), slow=()):
    rows = []
    for path, ok, out, fix in results:
        rows.append(f"**`{path}`**: {'runs' if ok else 'stops with an error'}\n\n{fence(out[:1500])}")
        if fix:
            rows.append(f"A fix that does run (the model's suggestion, check it says what you meant):\n\n"
                        f"{fence(fix[0])}\n\nwhich prints:\n\n{fence(fix[1][:800])}")
    bad = sum(1 for _, ok, _, _ in results if not ok)
    n = len(results)
    if n:
        top = (f"I ran {n} example program{'s' if n != 1 else ''} this pull request changes, at `{sha[:7]}`. "
               + (f"{bad} stopped with an error." if bad else ("It runs." if n == 1 else f"All {n} run.")
                  + " Check the output is what the example promises."))
    else:
        top = f"I tried the example programs this pull request changes, at `{sha[:7]}`, but none finished."
    if slow:
        top += (f" Still running after {TIMEOUT} seconds or printing more than {MAX_OUTPUT // 1000} KB, so not "
                "checked: " + ", ".join(f"`{s}`" for s in slow) + ". That's a limit of this bot, not a verdict.")
    if skipped:
        top += f" Not checked (one comment runs at most {MAX_EXAMPLES}): " + ", ".join(f"`{s}`" for s in skipped) + "."
    return f"{MARK}\n{HEAD}\n\n{top}\n\n" + "\n\n".join(rows) + FOOT


# ---------------------------------------------------------------- the two jobs (pure: they return a body or None)

def answer_question(clone, url, model, question, who):
    if not TRAWL_WORDS.search(plain(question)):
        return None, "not a question about Trawl or numbers"
    task = f"A contributor asks:\n{plain(question, 1200)}\nWrite a short program that shows the answer."
    program, ok, out = write_and_check(clone, url, model, task)
    if not ok or not out.strip():  # the verify gate: it didn't run, didn't finish, or printed nothing
        return None, f"program didn't run: {out[:200]}"
    return answer_body(who, program, out), "ok"


def check_pr(clone, url, model, gh_get, pr):
    files = []
    for page in range(1, 31):
        got = gh_get(f"/repos/{REPO}/pulls/{pr['number']}/files?per_page=100&page={page}")
        files += got
        if len(got) < 100:
            break
    if any(is_engine(f["filename"]) or is_engine(f.get("previous_filename") or "") for f in files):
        return None, "the PR changes Trawl itself, so main's Trawl can't judge it"
    progs = [f for f in files if is_example(f["filename"]) and f["status"] != "removed"]
    if not progs:
        return None, "no example programs changed"
    sha = pr["head"]["sha"]
    results, slow = [], []
    for f in progs[:MAX_EXAMPLES]:
        folder = f["filename"].rsplit("/", 1)[0]
        src = gh_get(f"/repos/{REPO}/contents/{quote(f['filename'])}?ref={sha}", raw=True)
        ok, out = run_code(Path(clone), src, folder)
        if ok is None:
            slow.append(f["filename"])
            continue
        fix = None
        if not ok:
            task = ("This Trawl program stops with an error. Fix it, keeping what it is meant to show.\n\n"
                    f"{src[:4000]}\n\nThe error:\n{out[-600:]}")
            try:
                cand, fixed_ok, fixed_out = write_and_check(clone, url, model, task, folder)
                fix = (cand, fixed_out) if fixed_ok else None
            except (OSError, ValueError):
                fix = None
        results.append((f["filename"], ok, out, fix))
    return pr_body(sha, results, [f["filename"] for f in progs[MAX_EXAMPLES:]], slow), "ok"


# ---------------------------------------------------------------- Night Clerk's hook

def invited(text):
    """The trigger phrase: a line starting with /trawl."""
    m = re.search(r"(?im)^\s*/trawl\b[ \t]*(.*)$", text or "")
    return m is not None, ((m.group(1) if m else "") + "\n" + re.sub(r"(?im)^\s*/trawl\b.*$", "", text or "")).strip()


def answers(clerk):
    """True while the Trawl bot would answer a /trawl: its job is on and its off switch is absent."""
    return bool(clerk.cfg["jobs"].get(STATE)) and not (HERE / OFF).exists()


def run(clerk, repo):
    """One pass for Night Clerk, for connabyss/trawl only. Same shape as pf_teammate.run."""
    if repo != REPO or (HERE / OFF).exists():
        return
    st = clerk.state.setdefault(STATE, {})
    st.setdefault("since", clerk.state.get("since"))
    day = clerk.local_time().strftime("%Y-%m-%d")
    if st.get("day") != day:
        st.update(day=day, posted=0)
    done = st.setdefault("done", {})
    if st["posted"] >= MAX_PER_DAY:
        return
    url, me, model = clerk.cfg["lmstudio_url"], clerk.cfg["bot_login"], clerk.cfg["lmstudio_model"]
    asks = []
    for c in clerk.gh.pages(f"/repos/{repo}/issues/comments?since={st['since']}&sort=updated&direction=desc", limit=10):
        user = c.get("user") or {}
        yes, question = invited(c.get("body"))
        if yes and f"c{c['id']}" not in done and user.get("type") != "Bot" and user.get("login") != me:
            asks.append((f"c{c['id']}", "done", int(c["issue_url"].rsplit("/", 1)[1]), question, user.get("login")))
    for it in clerk.gh.pages(f"/repos/{repo}/issues?state=open&labels={LABEL}&since={st['since']}", limit=10):
        stamp = clerk.gh.get(f"/repos/{repo}/pulls/{it['number']}")["head"]["sha"] if "pull_request" in it else "asked"
        if done.get(f"l{it['number']}") != stamp:
            question = f"{it.get('title') or ''}\n{it.get('body') or ''}".strip()  # a title alone can be the question
            asks.append((f"l{it['number']}", stamp, it["number"], question, it["user"]["login"]))
    # muted (CH 12-12): no uninvited comments on outside contributors' pull requests
    for pr in clerk.gh.pages(f"/repos/{repo}/pulls?state=open") if clerk.cfg.get("outside_comments", True) else []:
        user = pr.get("user") or {}
        if (pr.get("draft") or user.get("type") == "Bot" or user.get("login") in (OWNER, me)
                or pr["updated_at"] < st["since"] or done.get(f"p{pr['number']}") == pr["head"]["sha"]):
            continue
        asks.append((f"p{pr['number']}", pr["head"]["sha"], pr["number"], None, user.get("login")))
    if not asks or not clerk.brain.local_up():
        return
    clone = clerk.fresh_copy(repo)

    def gh_get(path, raw=False):
        return clerk.gh.call("GET", path, accept="application/vnd.github.raw" if raw else
                             "application/vnd.github+json")

    checked = {}

    def mark(key, value, sha, number):
        done[key] = sha if sha and key[0] in "lp" else value
        if sha:  # a checked PR: both ways it can be queued (label, outside PR) are done for this commit
            done[f"l{number}"] = done[f"p{number}"] = sha

    for key, value, number, question, who in asks:
        if (HERE / OFF).exists() or st["posted"] >= MAX_PER_DAY:
            return
        it = clerk.gh.get(f"/repos/{repo}/issues/{number}")
        if "pull_request" in it and number in checked:
            mark(key, value, checked[number], number)
            continue
        sha = None
        try:
            if "pull_request" in it:
                pr = clerk.gh.get(f"/repos/{repo}/pulls/{number}")
                sha = pr["head"]["sha"]
                body, why = check_pr(clone, url, model, gh_get, pr)
            else:
                body, why = answer_question(clone, url, model, question, who)
        except EngineTrouble as e:
            clerk.log(f"~ Trawl bot stopped this pass: {e}")
            return
        except (OSError, ValueError) as e:
            clerk.log(f"{repo}#{number}: Trawl bot skipped ({e})")
            continue
        if body is None:
            mark(key, value, sha, number)
            checked[number] = sha
            clerk.log(f"{repo}#{number}: Trawl bot stayed quiet ({why})")
            continue
        try:
            clerk.post_or_edit(repo, number, body, MARK)
        except OSError as e:
            clerk.log(f"{repo}#{number}: Trawl bot couldn't post ({e})")
            continue
        mark(key, value, sha, number)
        checked[number] = sha
        st["posted"] += 1
        clerk.log(f"{repo}#{number}: Trawl bot commented")


# ---------------------------------------------------------------- dry run by hand

def main(argv):
    kind, number = argv[0], int(argv[1])
    sys.path.insert(0, str(HERE))
    import night_clerk  # noqa: E402
    cfg = night_clerk.load_config(HERE / "night_clerk.json")
    gh = night_clerk.GitHub(os.environ.get("GH_TOKEN"))
    clone = HERE / cfg["shelf_dir"] / "trawl"
    url, model = cfg["lmstudio_url"], cfg["lmstudio_model"]

    def gh_get(path, raw=False):
        return gh.call("GET", path, accept="application/vnd.github.raw" if raw else "application/vnd.github+json")

    if kind == "pr":
        body, why = check_pr(clone, url, model, gh_get, gh.get(f"/repos/{REPO}/pulls/{number}"))
    else:
        it = gh.get(f"/repos/{REPO}/issues/{number}")
        body, why = answer_question(clone, url, model, argv[2] if len(argv) > 2 else it.get("body", ""),
                                    it["user"]["login"])
    print(body if body else f"(stays quiet: {why})")


if __name__ == "__main__":
    main(sys.argv[1:])
