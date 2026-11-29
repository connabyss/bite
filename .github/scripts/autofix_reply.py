"""After the bot fixer's Claude step (.github/workflows/bot-autofix.yml): answer each bot thread, resolve the
ones that are fixed or skipped, and post or update the one summary comment.

Reads $AUTOFIX_OUT/threads.json and handled.json (from autofix_gather.py) and replies.json and summary.md
(from Claude). Threads it answers go on the summary comment's handled list, so later rounds don't redo them,
even when Claude failed (a human looks at those instead). Needs GH_TOKEN, REPO, PR, ROUND and RUN_URL.
Standard library only.
"""
import json
import os
import pathlib
import subprocess

MARK = "<!-- bot-autofix -->"
REPO, PR = os.environ["REPO"], os.environ["PR"]
OUT = pathlib.Path(os.environ["AUTOFIX_OUT"])
RESOLVE = "mutation($id: ID!) { resolveReviewThread(input: {threadId: $id}) { thread { isResolved } } }"


def gh(*args, check=True):
    return subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8", check=check).stdout


def load(name, default):
    p = OUT / name
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def main():
    threads = {t["comment_id"]: t for t in load("threads.json", [])}
    handled = set(load("handled.json", []))
    replies = load("replies.json", None)
    summary_path = OUT / "summary.md"
    summary = summary_path.read_text(encoding="utf-8").strip() if summary_path.exists() else ""

    lines = []
    if replies is None:
        summary = summary or "The fixer couldn't finish this round, so nothing was changed. Type @claude to ask for a fix by hand."
        replies = []
    for r in replies:
        cid = r.get("comment_id")
        t = threads.get(cid)
        if not t:
            continue
        action = r.get("action", "maintainer")
        label = {"fixed": "Fixed", "skipped": "Skipped"}.get(action, "Left for the maintainer")
        body = f"{label} (bot autofix, round {os.environ['ROUND']}): {r.get('reply', '').strip()}"
        gh("api", f"repos/{REPO}/pulls/{PR}/comments/{cid}/replies", "-f", f"body={body}", check=False)
        if action in ("fixed", "skipped"):
            gh("api", "graphql", "-f", f"query={RESOLVE}", "-f", f"id={t['thread_id']}", check=False)
        lines.append(f"- {label}: `{t['path']}` line {t['line']}")
    handled |= set(threads)  # answered or not, a thread is never retried by the bot: a human takes over

    text = "\n".join([MARK, f"<!-- handled: {json.dumps(sorted(handled))} -->", "### Bot autofix", "", summary, "",
                      *lines, "", f"<sub>At most 2 rounds per pull request. Latest run: {os.environ['RUN_URL']}</sub>"])
    body_file = OUT / "comment.md"
    body_file.write_text(text, encoding="utf-8")
    ids = gh("api", "--paginate", f"repos/{REPO}/issues/{PR}/comments",
             "--jq", f'.[] | select(.body | contains("{MARK}")) | .id').split()
    if ids:
        gh("api", "-X", "PATCH", f"repos/{REPO}/issues/comments/{ids[-1]}", "-F", f"body=@{body_file}")
        print(f"updated comment {ids[-1]}")
    else:
        gh("pr", "comment", PR, "--repo", REPO, "--body-file", str(body_file))
        print("posted the summary comment")


if __name__ == "__main__":
    main()
