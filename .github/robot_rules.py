"""Rules every robot follows before it talks to an outside contributor. The same file sits in bite, trawl and
past-forever (and in Night Clerk's folder on the maintainer's PC), so each robot imports one copy of one rule.

- maintainer_spoke(comments, owner, since): once a maintainer (or check-in, which posts as the owner) has commented
  on a pull request or issue since its newest commit or event, our robots stay quiet toward the contributor. A
  person's word beats the robot's; robot status goes on the Robot manager's board instead (bite issue 87 and bite
  PR 430, 12-12, both caught by the maintainer).

- muted(): True while the maintainer has robots muted toward outside contributors (CH 12-12 "ok mute", after
  three robot slips on one newcomer's pull request). The Greeter workflow sets ROBOTS_QUIET; "false" turns them back
  on. Muted robots post nothing to the contributor and leave the news to the Robot manager's board.

Plain code, no packages.
"""
import os
from datetime import datetime, timezone


def muted():
    """True while ROBOTS_QUIET is "true" (set in the Greeter workflow's env)."""
    return os.environ.get("ROBOTS_QUIET", "").strip().lower() == "true"


def _when(t):
    if isinstance(t, (int, float)):
        return float(t)
    if not t:
        return 0.0
    return datetime.strptime(str(t)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()


def maintainer_spoke(comments, owner, since=0):
    """True when a person who runs the repo (the owner, or a member or collaborator) commented at or after `since`
    (a GitHub time or seconds; 0 = ever). Every robot that talks to an outside contributor checks this first and
    stays quiet when it's true. Robots never count, even with the owner's name in their body."""
    owner, since = (owner or "").lower(), _when(since)
    for c in comments or []:
        u = c.get("user") or {}
        if u.get("type") == "Bot" or (u.get("login") or "").endswith("[bot]"):
            continue
        if (u.get("login") or "").lower() != owner and c.get("author_association") not in (
                "OWNER", "MEMBER", "COLLABORATOR"):
            continue
        if _when(c.get("created_at")) >= since:
            return True
    return False
