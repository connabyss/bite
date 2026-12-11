"""Stranger sweep: once a day, read CH's front doors the way a newcomer would. Plain code, no AI, no key.

Copy Desk (copy_desk.py) reads each new comment as it's posted. Things that were true when posted go stale on
their own: a welcome post offers an issue that got closed, a pinned post links a page that moved. This sweep
re-reads, in every public repo CH owns:

- every pinned issue, every pinned Discussion, and any Discussion titled "Welcome..."
  - an issue offered as a starter ("grab one", "good first issue") that is now closed or assigned
  - a dead link (only a real 404 or 410 counts)
  - a claude.ai link (a stranger can't open it without a Claude login)
- a robot's "something needs fixing" issue (Findability report, Watchdog, a failing robot...) open over a day
  with nobody assigned: connabyss PR 36's Findability report kept reopening and nobody owned it (12-11)
- coverage: a repo that has had a pull request from outside but doesn't run Copy Desk
  (the thank-you workflow's coverage is checked by connabyss/connabyss watchdog.py, welcome_gaps)

What it finds goes in ONE issue in connabyss/bite (title below), edited in place each day and closed when
everything is clean. It never edits anyone's post: a post a person wrote is theirs to fix.

    python .github/stranger_sweep.py           # what the workflow runs (needs GITHUB_TOKEN)
    python .github/stranger_sweep.py --dry     # print what it would report, write nothing
"""
import argparse
import base64
import importlib.util
import os
import re
import sys
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("copy_desk", HERE / "copy_desk.py")
cd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cd)

OWNER = "connabyss"
HOME = "connabyss/bite"
TITLE = "Stranger sweep: what a newcomer would trip on"
MARK = "<!-- stranger-sweep -->"
SKIP_REPOS = {"coroner"}  # private and inactive (see copy-desk notes); public check below skips private anyway

ROBOTS = {"github-actions[bot]", "night-clerk-bite[bot]", "connabyss-bots[bot]"}
# robot issues that are logs or games by design, not "something needs fixing"
LOGS = ("Night shift report", "Fresh Catch", "The Night Ledger", "Hunting a(13)", TITLE)
STALE_HOURS = 24

PINNED = """query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) {
  pinnedIssues(first: 3) { nodes { issue { number title body url } } }
  pinnedDiscussions(first: 6) { nodes { discussion { number title body url } } } } }"""


def post_flags(text, repo, facts, links):
    """What a newcomer would trip on in one post. links(url) -> HTTP status or None."""
    flags = cd.starter_flags(text, facts, repo)
    body = cd.CODE.sub(" ", text or "")
    dead, seen = [], set()
    for url in re.findall(r"https?://[^\s<>()\[\]`\"']+", body):
        url = url.rstrip(".,;:!?*_")
        if url in seen:
            continue
        seen.add(url)
        # claude.ai pages need a Claude login (sessions, projects, chats, anything app-side); the bare
        # claude.ai/code page in our footers is public
        if re.match(r"https?://(?:www\.)?claude\.ai/(?!code/?$)\S", url):
            flags.append(f"links a claude.ai page a stranger can't open: {url}")
            continue
        if len(seen) <= 25 and links and links(url) in (404, 410):
            dead.append(url)
    if dead:
        flags.append("dead link" + ("s" if len(dead) > 1 else "") + ": " + ", ".join(dead[:5]))
    return flags


def unowned_reports(issues, now):
    """(number, title, url, days) for each robot issue that says something needs fixing, open over STALE_HOURS,
    with nobody assigned."""
    out = []
    for i in issues:
        if i.get("pull_request") or (i.get("user") or {}).get("login") not in ROBOTS or i.get("assignees"):
            continue
        if (i.get("title") or "").startswith(LOGS):
            continue
        opened = datetime.strptime(i["created_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        hours = (now - opened).total_seconds() / 3600
        if hours > STALE_HOURS:
            out.append((i["number"], i["title"], i["html_url"], int(hours // 24)))
    return out


def outside_prs(pulls):
    """Logins of people outside CH and his bots who opened any of these pull requests."""
    return sorted({p["user"]["login"] for p in pulls
                   if p.get("user") and p["user"]["login"] not in cd.OWNERS
                   and not p["user"]["login"].endswith("[bot]")})


def runs_copy_desk(workflows):
    """workflows: {file name: text}. True if one of them is Copy Desk or calls bite's."""
    return any("copy-desk" in name or "copy-desk.yml" in (text or "") for name, text in workflows.items())


def render(rows):
    lines = [MARK, f"**Stranger sweep** (plain code, no AI) read every pinned post and welcome post in CH's "
             f"public repos the way a newcomer would and found {len(rows)} thing{'' if len(rows) == 1 else 's'} "
             f"to fix:", ""]
    lines += [f"- [{label}]({url}): {flag}" for label, url, flag in rows]
    lines += ["", "Fix the post and this list updates on the next daily run, then the issue closes itself. "
              "Source: [.github/stranger_sweep.py](https://github.com/connabyss/bite/blob/main/.github/"
              "stranger_sweep.py)."]
    return "\n".join(lines)


class Sweep(cd.GitHub):
    def graphql(self, query, **variables):
        return self.call("POST", "/graphql", {"query": query, "variables": variables}) or {}

    def repos(self):
        got = []
        for page in range(1, 6):
            batch = self.call("GET", f"/users/{OWNER}/repos?type=owner&per_page=100&page={page}") or []
            got += batch
            if len(batch) < 100:
                break
        return [r["full_name"] for r in got if not (r.get("fork") or r.get("archived") or r.get("private"))
                and r["name"] not in SKIP_REPOS]

    def posts(self, repo):
        """(label, url, body) for each pinned issue, pinned Discussion and welcome Discussion."""
        out, owner, name = {}, *repo.split("/", 1)
        try:
            data = (self.graphql(PINNED, owner=owner, name=name).get("data") or {}).get("repository") or {}
            for n in (data.get("pinnedIssues") or {}).get("nodes") or []:
                it = n["issue"]
                out[it["url"]] = (f"{name}: pinned issue {it['number']}", it["url"], it.get("body") or "")
            for n in (data.get("pinnedDiscussions") or {}).get("nodes") or []:
                d = n["discussion"]
                out[d["url"]] = (f"{name}: pinned Discussion {d['number']}", d["url"], d.get("body") or "")
        except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError) as e:
            print(f"{repo}: couldn't read pinned posts ({e})")
        try:
            for d in self.call("GET", f"/repos/{repo}/discussions?per_page=50") or []:
                if re.match(r"(?i)\W*welcome", d.get("title") or "") and d["html_url"] not in out:
                    out[d["html_url"]] = (f"{name}: Discussion {d['number']}", d["html_url"], d.get("body") or "")
        except urllib.error.HTTPError as e:
            if e.code not in (404, 410):  # Discussions turned off is fine
                print(f"{repo}: couldn't list Discussions ({e.code})")
        except (urllib.error.URLError, OSError, ValueError) as e:
            print(f"{repo}: couldn't list Discussions ({e})")
        return list(out.values())

    def workflows(self, repo):
        out = {}
        try:
            for f in self.call("GET", f"/repos/{repo}/contents/.github/workflows") or []:
                if f.get("name", "").endswith((".yml", ".yaml")):
                    raw = self.call("GET", f"/repos/{repo}/contents/.github/workflows/{f['name']}") or {}
                    out[f["name"]] = base64.b64decode(raw.get("content") or "").decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
        return out

    def sweep(self):
        rows = []
        for repo in self.repos():
            facts = cd.Facts("", {}, self.issue_at)
            for label, url, body in self.posts(repo):
                for flag in post_flags(body, repo, facts, self.link_status):
                    rows.append((label, url, flag))
            try:
                open_issues = self.call("GET", f"/repos/{repo}/issues?state=open&per_page=100") or []
            except (urllib.error.URLError, OSError, ValueError) as e:
                print(f"{repo}: couldn't list issues ({e})")
                open_issues = []
            for num, title, url, days in unowned_reports(open_issues, datetime.now(timezone.utc)):
                rows.append((f"{repo.split('/')[1]}: issue {num}", url, f"a robot's report (\"{title}\") has been "
                             f"open {days} day{'' if days == 1 else 's'} with nobody assigned: fix it or assign "
                             "whoever will"))
            who = outside_prs(self.call("GET", f"/repos/{repo}/pulls?state=all&per_page=100") or [])
            if who and not runs_copy_desk(self.workflows(repo)):
                rows.append((f"{repo.split('/')[1]}: workflows", f"https://github.com/{repo}/tree/HEAD/.github/"
                             "workflows", f"has pull requests from outside ({', '.join(who[:3])}) but doesn't "
                             "run Copy Desk, so our replies there go unchecked: add the 25-line caller "
                             "(see connabyss/trawl .github/workflows/copy-desk.yml)"))
        return rows

    def report(self, rows):
        found = [i for i in self.call("GET", f"/repos/{HOME}/issues?state=all&creator=github-actions%5Bbot%5D"
                                             "&per_page=100") or []
                 if i.get("title") == TITLE and not i.get("pull_request")]
        issue = found[0] if found else None
        if not rows:
            if issue and issue["state"] == "open":
                self.call("POST", f"/repos/{HOME}/issues/{issue['number']}/comments",
                          {"body": "All clean today: every pinned and welcome post checks out. Closing."})
                self.call("PATCH", f"/repos/{HOME}/issues/{issue['number']}", {"state": "closed"})
            print("all clean")
            return
        body = render(rows)
        if issue:
            if issue.get("body") != body or issue["state"] != "open":
                self.call("PATCH", f"/repos/{HOME}/issues/{issue['number']}", {"body": body, "state": "open"})
        else:
            self.call("POST", f"/repos/{HOME}/issues", {"title": TITLE, "body": body})
        print(body)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry", action="store_true", help="print the report, write nothing")
    a = ap.parse_args(argv)
    sw = Sweep(os.environ.get("GITHUB_TOKEN"), HOME)
    rows = sw.sweep()
    if a.dry:
        print(render(rows) if rows else "all clean")
        return 0
    sw.report(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
