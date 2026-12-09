"""The hiring job: once a month, Night Clerk "hires" the next robot for the company of robots.

The org chart is a public file, room/seats.json on connabyss.github.io (drawn in the Machine Room's "the company"
fold). Every seat has a rank. On the first pass on or after the 1st of each month (10 AM, PC time), this picks the
best-ranked EMPTY seat that runs for $0 (GitHub Actions or this PC) and has a public "help wanted: build this robot"
issue, then:
  - says so on that issue (one comment: "this is the month's hire"), and
  - posts the job on the Night Ledger: what the robot does, its exceptional move, the honest catch, the issue link,
    and the CH simulator's vote (only when it has earned one, see ch_sim.py).
Anyone can take the job, a person or a coding AI: when their robot merges, the seat lights up with their name.

No model needed for the pick (the ranks decide). Off switch: a file named HIRING_OFF next to this one, or jobs.hire
false.   python hiring.py   prints this month's pick from the live file (posts nothing).
"""

import json
import re
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ch_sim  # noqa: E402

SEATS_URL = "https://raw.githubusercontent.com/connabyss/connabyss.github.io/main/room/seats.json"
OFF = "HIRING_OFF"
FREE = {"A", "PC"}  # GitHub Actions or the maintainer's PC: $0 forever
ISSUE = re.compile(r"^https://github\.com/(connabyss/[\w.-]+)/issues/(\d+)$")


def fetch(url=SEATS_URL):
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def pick(seats):
    """The best-ranked empty $0 seat with a help-wanted issue. Pure, for the tests."""
    open_ = [s for s in seats.get("seats", []) if s.get("status") == "empty" and s.get("runs_on") in FREE
             and ISSUE.match(s.get("issue") or "")]
    return min(open_, key=lambda s: s.get("rank", 999), default=None)


def post_body(month, seat, vote_line):
    return (f"<!-- night-clerk:hiring:{month} -->\n**Hiring this month: {seat['name']}** "
            f"({seat.get('dept', 'the company')}, seat #{seat.get('rank')} on the [org chart]"
            "(https://connabyss.github.io/room/#f-seats))\n\n"
            f"- **What it does:** {seat.get('what', '')}\n"
            f"- **The exceptional move:** {seat.get('move', '')}\n"
            f"- **Honest catch:** {seat.get('catch', 'none known')}\n"
            f"- **Runs on:** {'GitHub Actions' if seat['runs_on'] == 'A' else 'the maintainer PC, with a local model'} "
            "($0 forever: no paid AI at runtime)\n\n"
            f"The job post: {seat['issue']}. Anyone can take it, a person or a coding AI. When the robot merges, "
            f"its seat lights up in the Machine Room with the builder's name.\n\n{vote_line}\n\n"
            "<sub>Night Clerk's hiring job: picked by rank from room/seats.json, no model in the pick.</sub>")


def run(clerk, repo):
    """One pass, on the home repo only: the first pass on or after the 1st of each month, at or after 10 AM."""
    if repo != clerk.cfg.get("home_repo", "connabyss/bite") or (HERE / OFF).exists():
        return
    local = clerk.local_time()
    month = local.strftime("%Y-%m")
    st = clerk.state.setdefault("hire", {})
    if st.get("month") == month or local.hour < 10:
        return
    try:
        seat = pick(fetch())
    except (OSError, ValueError) as e:
        clerk.log(f"~ hiring: couldn't read the org chart: {e}")
        return
    st["month"] = month
    if not seat:
        clerk.log("hiring: no empty $0 seat with a job post left")
        return
    target, number = ISSUE.match(seat["issue"]).groups()
    clerk.write(clerk.gh.post, f"/repos/{target}/issues/{number}/comments", {"body": (
        f"<!-- night-clerk:hiring:{month} -->\n**This is {month}'s hire.** Night Clerk picked this seat as the next "
        "robot the company needs (best-ranked empty seat on the org chart). Want it? Comment to claim it, then "
        "open a pull request. When it merges, the seat lights up with your name.\n\n<sub>Night Clerk's hiring "
        "job, from the maintainer's PC. No model picked this: the ranks did.</sub>")})
    _, line = ch_sim.vote(clerk.cfg, f"Build this robot next: {seat['name']}: {seat.get('what', '')} "
                                     f"Exceptional move: {seat.get('move', '')}")
    clerk.write(clerk.gh.post, f"/repos/{repo}/issues/{clerk.ledger(repo)}/comments",
                {"body": post_body(month, seat, line)})
    st["issue"] = seat["issue"]


def main(argv):
    seat = pick(fetch(argv[0] if argv else SEATS_URL))
    print(json.dumps(seat, indent=1) if seat else "no empty $0 seat with a job post")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
