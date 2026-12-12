"""PF teammate: the local Past Forever model (pf-qwen7b in LM Studio) helping on connabyss/past-forever.

Questions are invite-only, so contributors aren't buried in bots: a comment with a line starting /pf
(say "/pf how do I show 1/7?"), or the pf-bot label on an issue or PR. Pull requests from people other than CH
that change examples/*.txt get the check without an invite (a PR with no example programs gets nothing).
One comment per issue or PR, edited in place.
Free to run (LM Studio on CH's PC, no paid AI).
- on an issue: the model writes a small program that shows the answer. It is only posted if it really runs in
  Past Forever (node cli.js) and prints something. The output in the comment is what the engine printed.
- on a PR: each changed example program (examples/*.txt) is run on the engine and the comment lists what it
  printed. If one stops with an error, the model may suggest a fix, and the fix is only shown if it runs.

Hard rules: anything it can't run, it doesn't post (it stays quiet). It never approves, merges or closes
(Night Clerk's write_allowed refuses those anyway). At most MAX_PER_DAY comments a day. Every comment says it is the
local PF bot. Off switch: a file named TEAMMATE_OFF next to this one, or jobs.teammate false.

  python pf_teammate.py issue 98     print what it would say on issue 98 (uses the issue text as the question)
  python pf_teammate.py pr 100       print what it would say on pull request 100
Both post nothing. They read GitHub with GH_TOKEN if set (gh auth token works).
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = "connabyss/past-forever"
OWNER = "connabyss"
MARK = "<!-- night-clerk:pf-teammate -->"
MAX_PER_DAY = 3
MAX_EXAMPLES = 5   # example programs run per PR; the rest are named as not checked
LABEL = "pf-bot"
MODEL = "pf-qwen7b"
# the system prompt the model was trained with: anything else makes it worse
SYSTEM = ("You write programs in Past Forever, a small programming language (10-adic numbers, loops that run "
          "forever). Reply with only the program, in one code block.")
# a question is worth a program only if it talks about the language itself
PF_WORDS = re.compile(r"\b(show|forever|digits?|loop|settle|ends in|repeat|hunt|why|10-adic|program|syntax|"
                      r"example|\d+\s*/\s*\d+)\b", re.I)
ENGINE_FILES = {"forever.js", "cli.js"}
HEAD = ("**Past Forever bot** (a local model, pf-qwen7b, running on the maintainer's PC. Not a person, and it can be wrong.)")
FOOT = ("\n\n<sub>Every program here was run in Past Forever (`node cli.js`) before posting, and the output shown "
        "is what the engine printed. This bot only comments: it never approves or merges. A maintainer has the "
        "final word.</sub>")


# ---------------------------------------------------------------- the engine and the model

class EngineTrouble(Exception):
    """Past Forever's engine couldn't be asked at all (no node, or an answer that isn't the --json object). That's
    a problem with this PC, not with the program, so it is never posted as a failing program."""


def run_pf(clone, program, timeout=30):
    """(ok, output). Runs one program on the engine in clone. A bad program is (False, why), never an exception."""
    fd, name = tempfile.mkstemp(suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", errors="replace") as f:  # closed before node reads it (Windows)
            f.write(program.strip() + "\n")
        p = subprocess.run(["node", "cli.js", "--json", name], cwd=clone, capture_output=True, text=True,
                           timeout=timeout, encoding="utf-8",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if not (p.stdout or "").strip():  # a crash with nothing printed is this PC's trouble, not a program error
            raise EngineTrouble(f"the engine printed nothing (exit {p.returncode})")
        got = json.loads(p.stdout)
    except subprocess.TimeoutExpired:
        return False, f"didn't finish in {timeout} seconds"
    except ValueError:
        raise EngineTrouble("the engine's answer wasn't JSON") from None
    except OSError as e:
        raise EngineTrouble(f"couldn't start node ({e})") from None
    finally:
        Path(name).unlink(missing_ok=True)
    if not isinstance(got, dict) or not isinstance(got.get("lines", []), list):
        raise EngineTrouble("the engine's answer wasn't the --json object")
    lines = [str(ln.get("text", "")) if isinstance(ln, dict) else str(ln) for ln in got.get("lines", [])]
    if got.get("error"):
        return False, "\n".join(lines + [f"error: {got['error']}"]).strip()
    return bool(lines), "\n".join(lines)


def code_of(answer):
    """The program inside the model's answer (it is trained to give one code block)."""
    m = re.search(r"```[a-zA-Z]*\n(.*?)```", answer, re.S)
    return (m.group(1) if m else answer).strip()


def ask_model(url, task, timeout=300):
    req = urllib.request.Request(url + "/chat/completions", method="POST",
                                 headers={"Content-Type": "application/json"}, data=json.dumps({
                                     "model": MODEL, "temperature": 0, "max_tokens": 400,
                                     "messages": [{"role": "system", "content": SYSTEM},
                                                  {"role": "user", "content": task}]}).encode())
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8")
    try:
        return code_of(json.loads(raw)["choices"][0]["message"]["content"] or "")
    except (KeyError, IndexError, TypeError) as e:  # an odd answer from LM Studio: skip, don't crash the pass
        raise ValueError(f"LM Studio's answer had no message ({type(e).__name__})") from None


def fence(text):
    return "```\n" + text.replace("```", "'''") + "\n```"


# ---------------------------------------------------------------- what it says

def plain(text, limit=1500):
    text = re.sub(r"<!--.*?-->", "", text or "", flags=re.S)
    text = re.sub(r"```.*?```", "[code]", text, flags=re.S)
    return text.strip()[:limit]


def is_question(body):
    text = plain(body)
    return "?" in text and bool(PF_WORDS.search(text))


def answer_body(who, program, out):
    hi = f"@{who} " if who else ""
    return (f"{MARK}\n{HEAD}\n\n{hi}Here's a small program that I think shows what you're asking about:\n\n"
            f"{fence(program)}\n\nPast Forever printed:\n\n{fence(out)}\n\nIf this misses your question, "
            f"ignore me: a maintainer will answer.{FOOT}")


def pr_body(sha, results, skipped=()):
    rows = []
    for path, ok, out, fix in results:
        rows.append(f"**`{path}`**: {'runs' if ok else 'stops with an error'}\n\n{fence(out[:1500])}")
        if fix:
            rows.append(f"A fix that does run (the model's suggestion, check it says what you meant):\n\n"
                        f"{fence(fix[0])}\n\nwhich prints:\n\n{fence(fix[1][:800])}")
    bad = sum(1 for _, ok, _, _ in results if not ok)
    n = len(results)
    which = (f"the {n} example program{'s' if n != 1 else ''} this pull request changes" if not skipped else
             f"{n} of the {n + len(skipped)} example programs this pull request changes")
    top = (f"I ran {which}, at `{sha[:7]}`. " + (f"{bad} stopped with an error." if bad else
                                                ("It runs." if n == 1 else f"All {n} run.")
                                                + " Check the output is what the example promises."))
    if skipped:
        top += " Not checked (one comment runs at most " + str(MAX_EXAMPLES) + "): " + ", ".join(
            f"`{s}`" for s in skipped) + "."
    return f"{MARK}\n{HEAD}\n\n{top}\n\n" + "\n\n".join(rows) + FOOT


# ---------------------------------------------------------------- the two jobs (pure: they return a body or None)

def answer_question(clone, url, title, question, who, invited=False):
    if not invited and not is_question(question):
        return None, "not a Past Forever question"
    # the issue title confuses the model (tested on #98), so it gets the question alone
    task = f"A contributor asks:\n{plain(question, 1200)}\nWrite a short program that shows the answer."
    program = ask_model(url, task)
    ok, out = run_pf(clone, program)
    if ok and out.strip() in ("can't see the end", "never settles") and "settle" not in question.lower():
        ok = False  # a dodge, not an answer
    if not ok:  # the verify gate: it didn't run (or printed nothing), so it stays quiet
        return None, f"program didn't run: {out[:200]}"
    return answer_body(who, program, out), "ok"


def check_pr(clone, url, gh_get, pr):
    files = []
    for page in range(1, 31):  # GitHub lists at most 3000 files, 100 a page
        got = gh_get(f"/repos/{REPO}/pulls/{pr['number']}/files?per_page=100&page={page}")
        files += got
        if len(got) < 100:
            break
    names = {f["filename"] for f in files}
    if names & ENGINE_FILES:
        return None, "the PR changes the engine itself, so main's engine can't judge it"
    progs = [f for f in files if f["filename"].startswith("examples/") and f["filename"].endswith(".txt")
             and f["status"] != "removed"]
    if not progs:
        return None, "no example programs changed"
    sha = pr["head"]["sha"]
    results = []
    for f in progs[:MAX_EXAMPLES]:
        src = gh_get(f"/repos/{REPO}/contents/{f['filename']}?ref={sha}", raw=True)
        ok, out = run_pf(clone, src)
        fix = None
        if not ok:
            task = ("This Past Forever program stops with an error. Fix it, keeping what it is meant to show.\n\n"
                    f"{src[:3000]}\n\nThe error:\n{out[-400:]}")
            try:
                cand = ask_model(url, task)
                fixed_ok, fixed_out = run_pf(clone, cand)
                fix = (cand, fixed_out) if fixed_ok else None
            except (OSError, ValueError):
                fix = None
        results.append((f["filename"], ok, out, fix))
    return pr_body(sha, results, [f["filename"] for f in progs[MAX_EXAMPLES:]]), "ok"


# ---------------------------------------------------------------- Night Clerk's hook

def invited(text):
    """The trigger phrase: a line starting with /pf (say "/pf how do I show 1/7?")."""
    m = re.search(r"(?im)^\s*/pf\b[ \t]*(.*)$", text or "")
    return m is not None, ((m.group(1) if m else "") + "\n" + re.sub(r"(?im)^\s*/pf\b.*$", "", text or "")).strip()


def run(clerk, repo):
    """One pass for Night Clerk. Answers questions only when invited (a comment with a line starting /pf, or the
    pf-bot label), and checks outside PRs that change example programs. One comment per issue or PR, edited in place. Only past-forever, only with the off switch
    absent, at most MAX_PER_DAY posts a day."""
    if repo != REPO or (HERE / "TEAMMATE_OFF").exists():
        return
    st = clerk.state.setdefault("teammate", {})
    st.setdefault("since", clerk.state.get("since"))
    day = clerk.local_time().strftime("%Y-%m-%d")
    if st.get("day") != day:
        st.update(day=day, posted=0)
    done = st.setdefault("done", {})
    if st["posted"] >= MAX_PER_DAY:
        return
    url, me = clerk.cfg["lmstudio_url"], clerk.cfg["bot_login"]
    asks = []  # (key, done value, number, question or None for a PR check)
    # newest first, so a new /pf is always on the first page however many comments came before it
    for c in clerk.gh.pages(f"/repos/{repo}/issues/comments?since={st['since']}&sort=updated&direction=desc", limit=1):
        user = c.get("user") or {}
        yes, question = invited(c.get("body"))
        if yes and f"c{c['id']}" not in done and user.get("type") != "Bot" and user.get("login") != me:
            asks.append((f"c{c['id']}", "done", int(c["issue_url"].rsplit("/", 1)[1]), question, user.get("login")))
    for it in clerk.gh.pages(f"/repos/{repo}/issues?state=open&labels={LABEL}&since={st['since']}", limit=1):
        # a labeled PR is checked again only when its code changes (a new head), so the bot's own comment, which
        # moves updated_at, never queues it again
        stamp = clerk.gh.get(f"/repos/{repo}/pulls/{it['number']}")["head"]["sha"] if "pull_request" in it else "asked"
        if done.get(f"l{it['number']}") != stamp:
            asks.append((f"l{it['number']}", stamp, it["number"], it.get("body") or "", it["user"]["login"]))
    # outside pull requests that change example programs get the check without an invite: it's the strongest skill,
    # and it is still one edited comment per pull request and counts toward the daily cap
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

    checked = {}  # PR number -> head SHA checked this pass: a label, an outside PR and a /pf can all point at one PR

    def mark(key, value, sha):  # label and outside-PR asks remember the head that was really checked
        done[key] = sha if sha and key[0] in "lp" else value

    for key, value, number, question, who in asks:
        if (HERE / "TEAMMATE_OFF").exists() or st["posted"] >= MAX_PER_DAY:
            return
        it = clerk.gh.get(f"/repos/{repo}/issues/{number}")
        if "pull_request" in it and number in checked:
            mark(key, value, checked[number])
            continue
        sha = None
        try:
            if "pull_request" in it:
                pr = clerk.gh.get(f"/repos/{repo}/pulls/{number}")
                sha = pr["head"]["sha"]
                body, why = check_pr(clone, url, gh_get, pr)
            else:
                body, why = answer_question(clone, url, it["title"], question, who, invited=True)
        except EngineTrouble as e:  # this PC's problem, not the program's: stop, nothing marked done, try next pass
            clerk.log(f"~ PF teammate stopped this pass: {e}")
            return
        except (OSError, ValueError) as e:  # LM Studio or GitHub hiccup on one item: try it again next pass
            clerk.log(f"{repo}#{number}: PF teammate skipped ({e})")
            continue
        if body is None:
            mark(key, value, sha)
            checked[number] = sha
            clerk.log(f"{repo}#{number}: PF teammate stayed quiet ({why})")
            continue
        try:
            clerk.post_or_edit(repo, number, body, MARK)  # its one comment here, edited if it's already there
        except OSError as e:  # GitHub didn't take it: not done, so the next pass tries again
            clerk.log(f"{repo}#{number}: PF teammate couldn't post ({e})")
            continue
        mark(key, value, sha)
        checked[number] = sha
        st["posted"] += 1
        clerk.log(f"{repo}#{number}: PF teammate commented")


# ---------------------------------------------------------------- dry run by hand

def main(argv):
    kind, number = argv[0], int(argv[1])
    sys.path.insert(0, str(HERE))
    import night_clerk  # noqa: E402
    cfg = night_clerk.load_config(HERE / "night_clerk.json")
    gh = night_clerk.GitHub(os.environ.get("GH_TOKEN"))
    clone = HERE / cfg["shelf_dir"] / "past-forever"
    url = cfg["lmstudio_url"]

    def gh_get(path, raw=False):
        return gh.call("GET", path, accept="application/vnd.github.raw" if raw else "application/vnd.github+json")

    if kind == "pr":
        body, why = check_pr(clone, url, gh_get, gh.get(f"/repos/{REPO}/pulls/{number}"))
    else:
        it = gh.get(f"/repos/{REPO}/issues/{number}")
        question = argv[2] if len(argv) > 2 else it.get("body", "")
        body, why = answer_question(clone, url, it["title"], question, it["user"]["login"])
    print(body if body else f"(stays quiet: {why})")


if __name__ == "__main__":
    main(sys.argv[1:])
