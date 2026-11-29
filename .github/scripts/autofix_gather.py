"""Decide whether the bot auto-fixer should run on one pull request, and gather what the bots said
(.github/workflows/bot-autofix.yml).

It runs only on the maintainer's own pull requests (or Claude's), from a branch in this repo, and at most
MAX_ROUNDS times per pull request. Rounds and answered threads are remembered in the fixer's own summary comment
(posted by FIXER, the workflow's GITHUB_TOKEN identity); a look-alike comment from anyone else is ignored. It prints run=true to $GITHUB_OUTPUT only when there is something new to
fix: a review bot left a review thread nobody has resolved or answered yet, or asked for a change since the
last push.
Otherwise Claude never starts, so it costs nothing.

Writes autofix/bots.md (every bot review, inline thread and comment, in full, with the ids the reply step
needs), autofix/diff.patch and autofix/threads.json. Needs GH_TOKEN, REPO and PR. Standard library only.
"""
import json
import os
import pathlib
import re
import subprocess

MARK = "<!-- bot-autofix -->"
FIXER = "github-actions[bot]"  # who posts the summary comment; only its comments are trusted
MAX_ROUNDS = 2
LIMIT = 400_000  # characters of bot feedback handed to Claude in one round
AUTHORS = {"connabyss", "claude[bot]"}  # whose pull requests it may push to
REPO, PR = os.environ["REPO"], os.environ["PR"]
OUT = pathlib.Path(os.environ.get("AUTOFIX_OUT", "autofix"))

THREADS_QUERY = """
query($owner: String!, $name: String!, $pr: Int!, $after: String) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $pr) {
      reviewThreads(first: 50, after: $after) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id isResolved isOutdated path line
          comments(first: 30) { nodes { databaseId body createdAt author { login __typename } } }
        }
      }
    }
  }
}"""


def gh(*args):
    r = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8", check=True)
    return r.stdout


def fixer_state(talk):
    """(rounds run, thread ids answered, review ids seen) from the fixer's own summary comment; other authors
    are ignored."""
    rounds, handled, seen = 0, set(), set()
    for c in talk:
        body = c.get("body") or ""
        if MARK not in body or (c.get("user") or {}).get("login") != FIXER:
            continue
        m = re.search(r"<!-- rounds: (\d+) -->", body)
        rounds = max(rounds, int(m.group(1)) if m else 1)
        m = re.search(r"<!-- handled: (\[.*?\]) -->", body)
        handled |= set(json.loads(m.group(1))) if m else set()
        m = re.search(r"<!-- reviews: (\[.*?\]) -->", body)
        seen |= set(json.loads(m.group(1))) if m else set()
    return rounds, handled, seen


def api(path):
    return [x for page in json.loads(gh("api", "--paginate", "--slurp", path)) for x in page]


def threads():
    owner, name = REPO.split("/")
    out, after = [], None
    while True:
        args = ["api", "graphql", "-f", f"query={THREADS_QUERY}", "-f", f"owner={owner}", "-f", f"name={name}",
                "-F", f"pr={PR}"]
        if after:
            args += ["-f", f"after={after}"]
        page = json.loads(gh(*args))["data"]["repository"]["pullRequest"]["reviewThreads"]
        out += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            return out
        after = page["pageInfo"]["endCursor"]


def is_bot(login):
    return (login or "").endswith("[bot]") or login in {"coderabbitai", "copilot-pull-request-reviewer"}


def gql_bot(author):
    """GraphQL gives bot logins without "[bot]" (greptile-apps), so trust its actor type first."""
    return bool(author) and (author.get("__typename") == "Bot" or is_bot(author.get("login")))


def clean(text):
    return re.sub(r"<!--.*?-->", "", text or "", flags=re.S).strip()


def say(run, why, **extra):
    print(f"run: {run} ({why})")
    with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a", encoding="utf-8") as f:
        f.write(f"run={'true' if run else 'false'}\n")
        for k, v in extra.items():
            f.write(f"{k}={v}\n")
    return run


def main():
    pr = json.loads(gh("api", f"repos/{REPO}/pulls/{PR}"))
    if pr["state"] != "open":
        return say(False, "pull request is not open")
    if pr["head"]["repo"] is None or pr["head"]["repo"]["full_name"] != REPO:
        return say(False, "branch is in a fork: the fixer never pushes to forks")
    if pr["user"]["login"] not in AUTHORS:
        return say(False, f"opened by {pr['user']['login']}: the fixer only works on {sorted(AUTHORS)}")

    talk = api(f"repos/{REPO}/issues/{PR}/comments")
    rounds, handled, seen = fixer_state(talk)  # counted per run, so a round that changed nothing still counts
    if rounds >= MAX_ROUNDS:
        return say(False, f"already ran {rounds} rounds (cap {MAX_ROUNDS}): the rest is for a human")

    commits = api(f"repos/{REPO}/pulls/{PR}/commits")
    # an ask only counts if nobody pushed after it (a later push gets a fresh review anyway)
    last_push = max((c["commit"]["committer"]["date"] for c in commits), default="")
    reviews = api(f"repos/{REPO}/pulls/{PR}/reviews")
    all_threads = threads()

    # Sections go to Claude whole, never cut mid-comment. Threads to handle come first; one that doesn't fit
    # in LIMIT stays pending for a later round (never marked handled), and other sections are left out.
    todo_parts, parts, open_threads, new_ask, asked_reviews = [], [], [], False, set()
    for r in reviews:
        login = r["user"]["login"]
        body = r.get("body") or ""
        if not is_bot(login) or not body.strip():
            continue
        m = re.search(r"Actionable comments posted:\s*(\d+)", body)
        asked = r["state"] == "CHANGES_REQUESTED" or bool(m and int(m.group(1)) > 0)
        # a review whose asks an earlier round already weighed never re-runs; a new one counts only once its
        # body actually fits in what Claude reads (see below)
        ask = (r["id"], (r.get("submitted_at") or "") > last_push) if asked and r["id"] not in seen else None
        parts.append((f"## Review by {login} ({r['state']}, {r.get('submitted_at')})\n\n{clean(body)}", ask))

    for t in all_threads:
        cs = t["comments"]["nodes"]
        if not cs or not gql_bot(cs[0]["author"]):
            continue
        root = cs[0]["databaseId"]
        state = "resolved" if t["isResolved"] else ("outdated" if t["isOutdated"] else "open")
        todo = state != "resolved" and root not in handled
        # only bots and the pull request's own people speak to Claude; anyone else's reply is left out
        convo = "\n\n".join(f"**{(c['author'] or {}).get('login')}** ({c['createdAt']}):\n{clean(c['body'])}"
                            if gql_bot(c["author"]) or (c["author"] or {}).get("login") in AUTHORS
                            else f"**{(c['author'] or {}).get('login')}**: [reply left out: not a bot or the author]"
                            for c in cs)
        section = (f"## Thread comment_id={root} on {t['path']} line {t['line']} [{state}"
                   f"{', TO HANDLE' if todo else ', already handled'}]\n\n{convo}")
        if todo:
            todo_parts.append((section, {"thread_id": t["id"], "comment_id": root, "path": t["path"], "line": t["line"]}))
        else:
            parts.append((section, None))

    for c in talk:
        if is_bot(c["user"]["login"]) and MARK not in (c.get("body") or ""):
            referee_ask = ("<!-- bot-referee -->" in c["body"] and c["user"]["login"] == FIXER
                           and c["updated_at"] > last_push and "fix it" in c["body"].lower())
            # like a review ask, the referee's "fix it" counts only if its comment fits in what Claude reads
            parts.append((f"## Comment by {c['user']['login']} ({c['updated_at']})\n\n{clean(c['body'])}",
                          (None, True) if referee_ask else None))

    kept, size, left_out = [], 0, 0
    for section, thread in todo_parts:
        if size + len(section) > LIMIT:
            left_out += 1
            continue
        kept.append(section)
        open_threads.append(thread)
        size += len(section)
    for section, ask in parts:
        if size + len(section) > LIMIT:
            left_out += 1  # a review left out stays unseen, so its ask waits for a later round
            continue
        kept.append(section)
        size += len(section)
        if ask:
            if ask[0] is not None:
                asked_reviews.add(ask[0])
            new_ask |= ask[1]
    if left_out:
        kept.append(f"## Note\n\n{left_out} more section(s) were too long to include; they stay for a later round.")

    if not open_threads and not new_ask:
        return say(False, "no unhandled bot thread that fits and no new ask since the last push")

    OUT.mkdir(exist_ok=True)
    (OUT / "bots.md").write_text("\n\n---\n\n".join(kept), encoding="utf-8")
    (OUT / "reviews.json").write_text(json.dumps(sorted(seen | asked_reviews)), encoding="utf-8")
    (OUT / "threads.json").write_text(json.dumps(open_threads, indent=1), encoding="utf-8")
    (OUT / "diff.patch").write_text(gh("pr", "diff", PR, "--repo", REPO)[:150000], encoding="utf-8")
    (OUT / "handled.json").write_text(json.dumps(sorted(handled)), encoding="utf-8")
    return say(True, f"{len(open_threads)} thread(s) to handle, new ask: {new_ask}",
               round=rounds + 1, head_ref=pr["head"]["ref"])


if __name__ == "__main__":
    main()
