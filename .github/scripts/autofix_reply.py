"""After the bot fixer's Claude step (.github/workflows/bot-autofix.yml): answer each bot thread, resolve the
ones that are fixed or skipped, and post or update the one summary comment.

Reads $AUTOFIX_OUT/threads.json and handled.json (from autofix_gather.py) and replies.json and summary.md
(from Claude). Threads it saw go on the summary comment's handled list, and the round count goes up, even when
Claude or a reply failed: those are handed to the maintainer in the summary instead of retried by the bot.
With --reserve (before Claude starts) it only records the round, so a run whose last step fails still counts.
Needs GH_TOKEN, REPO, PR, ROUND and RUN_URL. Standard library only.
"""
import json
import os
import pathlib
import subprocess
import sys

MARK = "<!-- bot-autofix -->"
FIXER = "github-actions[bot]"  # this script posts as the workflow's GITHUB_TOKEN; only its comments are trusted
REPO, PR = os.environ["REPO"], os.environ["PR"]
OUT = pathlib.Path(os.environ["AUTOFIX_OUT"])
RESOLVE = "mutation($id: ID!) { resolveReviewThread(input: {threadId: $id}) { thread { isResolved } } }"


def run(*args):
    return subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8")


def gh(*args):
    r = run(*args)
    if r.returncode:
        raise RuntimeError(f"gh {args[0]} {args[1] if len(args) > 1 else ''} failed: {r.stderr.strip()[:300]}")
    return r.stdout


def load(name, default):
    p = OUT / name
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def good(r):
    """Claude writes replies.json, so only an entry with a numeric comment_id and a text action counts."""
    return (isinstance(r, dict) and isinstance(r.get("comment_id"), int) and not isinstance(r.get("comment_id"), bool)
            and isinstance(r.get("action", "maintainer"), str))


def post(text):
    """Write the one summary comment (update the fixer's latest, or post it). Raises if GitHub refuses."""
    body_file = OUT / "comment.md"
    body_file.write_text(text, encoding="utf-8")
    ids = gh("api", "--paginate", f"repos/{REPO}/issues/{PR}/comments",
             "--jq", f'.[] | select(.user.login == "{FIXER}" and (.body | contains("{MARK}"))) | .id').split()
    if ids:
        gh("api", "-X", "PATCH", f"repos/{REPO}/issues/comments/{ids[-1]}", "-F", f"body=@{body_file}")
        print(f"updated comment {ids[-1]}")
    else:
        gh("pr", "comment", PR, "--repo", REPO, "--body-file", str(body_file))
        print("posted the summary comment")


def markers(handled, reviews):
    return [MARK, f"<!-- rounds: {os.environ['ROUND']} -->", f"<!-- handled: {json.dumps(sorted(handled))} -->",
            f"<!-- reviews: {json.dumps(sorted(reviews))} -->"]


def reserve():
    """Count the round on GitHub before Claude spends anything. If this fails, the job stops: no paid run goes
    uncounted, so the 2-round cap holds even when the last step can't post."""
    post("\n".join([*markers(load("handled.json", []), load("reviews.json", [])), "### Bot autofix", "",
                     f"Round {os.environ['ROUND']} is running.", "",
                     f"<sub>At most 2 rounds per pull request. Latest run: {os.environ['RUN_URL']}</sub>"]))


def main():
    threads = {t["comment_id"]: t for t in load("threads.json", [])}
    handled = set(load("handled.json", []))
    reviews = load("reviews.json", [])  # reviews whose asks this or an earlier round weighed
    replies = load("replies.json", None)
    summary_path = OUT / "summary.md"
    summary = summary_path.read_text(encoding="utf-8").strip() if summary_path.exists() else ""

    lines = []
    if replies is None:
        summary = summary or ("The fixer didn't finish this round. It may already have pushed part of a fix, so check "
                              "the latest commit. The threads below are left for you; type @claude to ask for help.")
        replies = []
    # Claude writes this file, so never trust its shape: a bad entry is just an unanswered thread, and the
    # round still gets counted below
    replies = [r for r in replies if good(r)] if isinstance(replies, list) else []
    for r in replies:
        cid = r.get("comment_id")
        t = threads.get(cid)
        if not t:
            continue
        action = r.get("action", "maintainer")
        label = {"fixed": "Fixed", "skipped": "Skipped"}.get(action, "Left for the maintainer")
        body = f"{label} (bot autofix, round {os.environ['ROUND']}): {str(r.get('reply') or '').strip()}"
        if run("api", f"repos/{REPO}/pulls/{PR}/comments/{cid}/replies", "-f", f"body={body}").returncode:
            lines.append(f"- Couldn't post the reply, left open for you: `{t['path']}` line {t['line']} ({label})")
            continue  # never resolve a thread whose answer didn't land
        if action in ("fixed", "skipped"):
            if run("api", "graphql", "-f", f"query={RESOLVE}", "-f", f"id={t['thread_id']}").returncode:
                label += ", couldn't resolve the thread"
        lines.append(f"- {label}: `{t['path']}` line {t['line']}")
    answered = {r.get("comment_id") for r in replies}
    lines += [f"- Not answered this round, left for you: `{t['path']}` line {t['line']}"
              for cid, t in threads.items() if cid not in answered]
    handled |= set(threads)  # answered or not, a thread is never retried by the bot: a human takes over

    text = "\n".join([*markers(handled, reviews), "### Bot autofix", "", summary, "",
                      *lines, "", f"<sub>At most 2 rounds per pull request. Latest run: {os.environ['RUN_URL']}</sub>"])
    post(text)


if __name__ == "__main__":
    reserve() if sys.argv[1:] == ["--reserve"] else main()
