"""Gather what the review bots said on one pull request, for the bot referee (.github/workflows/bot-referee.yml).

Writes referee/bots.md (every bot's reviews and comments) and referee/diff.patch, and prints run=true to
$GITHUB_OUTPUT only when there is something to settle:
  - at least two different bots spoke, and
  - at least one of them asked for a change (an inline comment, "changes requested", or CodeRabbit's
    "Actionable comments posted: N" with N > 0), and
  - a bot said something new since the referee's last verdict.
Otherwise the referee stays quiet and Claude never runs (costs nothing).
Needs GH_TOKEN, REPO and PR in the environment. Standard library only.
"""
import json
import os
import pathlib
import re
import subprocess

MARK = "<!-- bot-referee -->"
AUTOFIX = "<!-- bot-autofix -->"
SEEN = re.compile(r"<!-- referee-seen: (\S+) -->")
REPO, PR = os.environ["REPO"], os.environ["PR"]
OUT = pathlib.Path("referee")


def api(path):
    r = subprocess.run(["gh", "api", "--paginate", "--slurp", path], capture_output=True, text=True,
                       encoding="utf-8", check=True)
    return [x for page in json.loads(r.stdout) for x in page]


def is_bot(user):
    return bool(user) and (user.get("type") == "Bot" or user.get("login", "").endswith("[bot]"))


def clip(text, n=3000):
    text = re.sub(r"<!--.*?-->", "", text or "", flags=re.S).strip()
    return text if len(text) <= n else text[:n] + "\n[... cut ...]"


def main():
    reviews = api(f"repos/{REPO}/pulls/{PR}/reviews")
    inline = api(f"repos/{REPO}/pulls/{PR}/comments")
    talk = api(f"repos/{REPO}/issues/{PR}/comments")
    # our own comments START with their marker; a bot that merely quotes a marker still counts as a voice
    def ours(c, mark):
        return (c.get("body") or "").lstrip().startswith(mark)
    # only a verdict github-actions posted counts as the referee's own; anyone else's copy is just a comment
    def verdict(c):
        return ours(c, MARK) and (c.get("user") or {}).get("login") == "github-actions[bot]"
    # the verdict records the newest bot remark it weighed (<!-- referee-seen: ... -->), so a remark that lands
    # while the verdict is being written still counts as new; older verdicts fall back to their edit time
    last_verdict = max((SEEN.search(c["body"]).group(1) if SEEN.search(c["body"]) else c["updated_at"]
                        for c in talk if verdict(c)), default="")
    # the referee never weighs itself or the auto-fixer (bot-autofix.yml), which acts on its verdict
    talk = [c for c in talk if not verdict(c) and not ours(c, AUTOFIX)]

    voices, asks, newest, parts = set(), False, "", []
    for r in reviews:
        if is_bot(r["user"]) and (r.get("body") or "").strip():
            voices.add(r["user"]["login"])
            newest = max(newest, r.get("submitted_at") or "")
            asks |= r["state"] == "CHANGES_REQUESTED"
            m = re.search(r"Actionable comments posted:\s*(\d+)", r["body"])
            asks |= bool(m and int(m.group(1)) > 0)
            parts.append(f"### Review by {r['user']['login']} ({r['state']})\n\n{clip(r['body'])}")
    for c in inline:
        if is_bot(c["user"]):
            voices.add(c["user"]["login"])
            newest = max(newest, c["updated_at"])
            asks = True
            parts.append(f"### Inline comment by {c['user']['login']} on {c['path']} line {c.get('line') or c.get('original_line')}"
                         f"\n\n{clip(c['body'], 2000)}")
    for c in talk:
        if is_bot(c["user"]):
            voices.add(c["user"]["login"])
            newest = max(newest, c["updated_at"])
            parts.append(f"### Comment by {c['user']['login']}\n\n{clip(c['body'])}")

    run = len(voices) >= 2 and asks and newest > last_verdict
    print(f"bots: {sorted(voices)}; asked for a change: {asks}; new since last verdict: {newest > last_verdict}; run: {run}")
    if run:
        OUT.mkdir(exist_ok=True)
        (OUT / "bots.md").write_text("\n\n".join(parts)[:60000], encoding="utf-8")
        diff = subprocess.run(["gh", "pr", "diff", PR, "--repo", REPO], capture_output=True, text=True, encoding="utf-8")
        (OUT / "diff.patch").write_text(diff.stdout[:80000], encoding="utf-8")
    with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a", encoding="utf-8") as f:
        f.write(f"run={'true' if run else 'false'}\nseen={newest}\n")


if __name__ == "__main__":
    main()
