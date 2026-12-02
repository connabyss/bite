"""OpenSSF Scorecard habits for every workflow (2026-12-02): actions pinned to a full commit SHA, so a moved tag
can't swap in new code, and no write access granted to the whole workflow, only to the jobs that need it."""
import re
from pathlib import Path

FLOWS = sorted((Path(__file__).resolve().parent.parent / ".github" / "workflows").glob("*.yml"))
SCORED = {"contents", "actions", "statuses", "checks", "deployments", "packages", "security-events"}


def top_level_permissions(text):
    m = re.search(r"^permissions:(.*)\n((?:[ \t]+.*\n)*)", text, re.M)
    if not m:
        return None
    inline = m.group(1).split("#")[0].strip()
    if inline:
        return inline
    return dict(re.findall(r"^\s+([\w-]+):\s*(\w+)", m.group(2), re.M))


def test_every_action_is_pinned_to_a_commit():
    uses = [(f.name, u) for f in FLOWS
            for u in re.findall(r"^\s*-?\s*uses:\s*([^\s#]+)", f.read_text(encoding="utf-8"), re.M)]
    loose = [f"{name}: {u}" for name, u in uses if not u.startswith("./") and not re.search(r"@[0-9a-f]{40}$", u)]
    assert loose == []


def test_no_workflow_hands_write_access_to_every_job():
    assert FLOWS
    for f in FLOWS:
        perms = top_level_permissions(f.read_text(encoding="utf-8"))
        assert perms is not None, f"{f.name} has no top-level permissions"
        if isinstance(perms, str):
            assert perms in ("{}", "read-all"), f.name
        else:
            assert not {k for k, v in perms.items() if v == "write"} & SCORED, f"{f.name}: {perms}"
