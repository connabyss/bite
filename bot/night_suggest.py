"""Night shift, part two: applies CodeRabbit's exact suggestion blocks while Claude is out, and keeps them only if CI
stays green.

Claude lists the pull requests in the handoff, each pinned to the commit it checked:

    "suggest": [{"repo": "connabyss/bite", "pr": 379, "sha": "<head commit>"}]

For each one, on our own pull requests only (opened by the owner or our own bots, branch in the same repo, never the
site), Night Clerk takes every CodeRabbit review comment on that exact commit that holds one ```suggestion block,
puts those lines in place of the lines the comment points at, and commits each changed file to the branch. Plain
code, no model: a comment with no suggestion block, or two blocks, or lines that overlap another suggestion, is
skipped. On a later pass it looks at the checks on the new head: all green, it keeps the commit; anything red, it puts
every file back the way it was and leaves a note for Claude in the night shift log. A push by anyone else in between
means hands off: it leaves the branch alone and says so.
"""
import base64
import re
import urllib.error

BOT = "coderabbitai[bot]"
OUR_BOTS = {"connabyss-bots[bot]", "night-clerk-bite[bot]"}
GREEN = {"success", "skipped", "neutral"}
BLOCK = re.compile(r"```suggestion[^\n]*\n(.*?)```", re.S)
SHA = re.compile(r"[0-9a-f]{40}")
REPO = re.compile(r"[a-z0-9_.-]+/[a-z0-9_.-]+")


def parse(handoff_json):
    """The handoff's "suggest" list, cleaned. Anything malformed is dropped."""
    out = []
    for it in handoff_json.get("suggest") or [] if isinstance(handoff_json.get("suggest"), list) else []:
        try:
            repo, pr, sha = str(it["repo"]).lower(), int(it["pr"]), str(it["sha"]).lower()
        except (KeyError, TypeError, ValueError):
            continue
        if REPO.fullmatch(repo) and SHA.fullmatch(sha) and pr > 0:
            out.append({"repo": repo, "pr": pr, "sha": sha})
    return out


def suggestions(comments, sha):
    """CodeRabbit's exact suggestions on that commit: [{path, start, end, text}]. Pure, for the tests."""
    out = []
    for c in comments:
        if (c.get("user") or {}).get("login") != BOT or c.get("commit_id") != sha or c.get("side", "RIGHT") != "RIGHT":
            continue
        blocks = BLOCK.findall(c.get("body") or "")
        end = c.get("line")
        if len(blocks) != 1 or not end or not c.get("path"):
            continue  # fuzzy advice, or more than one way to read it: skipped
        out.append({"path": c["path"], "start": int(c.get("start_line") or end), "end": int(end),
                    "text": blocks[0]})
    return out


def apply(text, sugs):
    """The file with the suggestions in place (each replaces lines start..end, 1-based), or None if two overlap or
    one points past the end. Pure, for the tests."""
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)
    taken = set()
    for s in sugs:
        span = set(range(s["start"], s["end"] + 1))
        if s["start"] < 1 or s["end"] > len(lines) or s["start"] > s["end"] or span & taken:
            return None
        taken |= span
    for s in sorted(sugs, key=lambda s: -s["start"]):
        new = s["text"][:-1] if s["text"].endswith("\n") else s["text"]
        lines[s["start"] - 1:s["end"]] = new.split("\n") if new else []
    return nl.join(lines)


def ours(p, repo, owner):
    """Only our own pull requests: opened by the owner or our bots, from a branch in the same repo."""
    who = (p.get("user") or {}).get("login", "")
    head_repo = ((p.get("head") or {}).get("repo") or {}).get("full_name", "")
    return (who.lower() == owner or who in OUR_BOTS) and head_repo.lower() == repo


def checks(gh, repo, sha):
    """"green", "red" or "waiting" for every check on that commit."""
    runs = (gh.get(f"/repos/{repo}/commits/{sha}/check-runs?per_page=100") or {}).get("check_runs") or []
    if not runs or any(r.get("status") != "completed" for r in runs):
        return "waiting"
    return "green" if all(r.get("conclusion") in GREEN for r in runs) else "red"


def put_file(gh, repo, path, branch, content_b64, blob_sha, message):
    if branch in ("main", "master"):
        raise PermissionError(f"night shift never commits to {branch}")
    got = gh.gh.call("PUT", f"/repos/{repo}/contents/{path}",
                     {"message": message, "content": content_b64, "sha": blob_sha, "branch": branch})
    return got["commit"]["sha"], got["content"]["sha"]


def start(gh, item, owner, never, log):
    """Apply the suggestions on one listed pull request. Returns the record to watch, or None (with why logged)."""
    repo, pr, sha = item["repo"], item["pr"], item["sha"]
    if repo in never:
        return None
    p = gh.get(f"/repos/{repo}/pulls/{pr}")
    if p.get("state") != "open" or (p.get("head") or {}).get("sha") != sha or not ours(p, repo, owner):
        log(f"night shift: suggestions on {repo}#{pr} skipped: not open, moved past {sha[:7]}, or not our own")
        return None
    sugs = suggestions(gh.pages(f"/repos/{repo}/pulls/{pr}/comments"), sha)
    if not sugs:
        return None
    branch, files, head = p["head"]["ref"], {}, sha
    if branch == (p.get("base") or {}).get("ref"):
        return None
    for path in sorted({s["path"] for s in sugs}):
        got = gh.get(f"/repos/{repo}/contents/{path}?ref={head}")
        old = base64.b64decode(got["content"]).decode("utf-8")
        new = apply(old, [s for s in sugs if s["path"] == path])
        if new is None or new == old:
            log(f"night shift: a suggestion on {repo}#{pr} in {path} didn't fit, skipped")
            continue
        head, blob = put_file(gh, repo, path, branch, base64.b64encode(new.encode("utf-8")).decode(), got["sha"],
                              f"Apply CodeRabbit's suggestion in {path} (night shift)")
        files[path] = {"old": got["content"].replace("\n", ""), "blob": blob}
    if not files:
        return None
    log(f"night shift: applied CodeRabbit's suggestions on {repo}#{pr} ({', '.join(files)}), now {head[:7]}")
    return {"repo": repo, "pr": pr, "branch": branch, "head": head, "files": files}


def watch(gh, rec, log):
    """A later pass: keep, put back, or wait. Returns (done, line for the handoff log or None)."""
    repo, pr = rec["repo"], rec["pr"]
    p = gh.get(f"/repos/{repo}/pulls/{pr}")
    if (p.get("head") or {}).get("sha") != rec["head"]:
        return True, f"{repo}#{pr}: someone pushed after the suggestion commit, so it's left as it is (Claude, check it)"
    state = checks(gh, repo, rec["head"])
    if state == "waiting":
        return False, None
    if state == "green":
        log(f"night shift: CodeRabbit's suggestions on {repo}#{pr} kept, CI green")
        return True, f"applied CodeRabbit's suggestions on {repo}#{pr}, CI green, kept at `{rec['head'][:7]}`"
    for path, f in rec["files"].items():
        put_file(gh, repo, path, rec["branch"], f["old"], f["blob"],
                 f"Put {path} back: CodeRabbit's suggestion turned CI red (night shift)")
    log(f"night shift: CodeRabbit's suggestions on {repo}#{pr} turned CI red, put back")
    return True, (f"{repo}#{pr}: CodeRabbit's suggestions turned CI red at `{rec['head'][:7]}`, so they're put back. "
                  "Claude, look at it.")


def run(gh_for, items, st, owner, never, dry_run, log, stopped):
    """One pass over the "suggest" list. st is the night shift's saved state. Returns lines for the handoff log."""
    st.setdefault("suggest_done", [])
    st.setdefault("suggest_watch", [])
    lines = []
    for rec in list(st["suggest_watch"]):
        try:
            done, line = watch(gh_for(rec["repo"]), rec, log)
        except (urllib.error.URLError, OSError, ValueError, KeyError, PermissionError) as e:
            log(f"~ night shift: watching {rec['repo']}#{rec['pr']} skipped this pass: {e}")
            continue
        if done:
            st["suggest_watch"].remove(rec)
        if line:
            lines.append(line)
    for item in items:
        key = f"{item['repo']}#{item['pr']}@{item['sha']}"
        if key in st["suggest_done"] or stopped():
            continue
        if dry_run:
            log(f"night shift (dry run): would apply CodeRabbit's suggestions on {item['repo']}#{item['pr']}")
            continue
        try:
            rec = start(gh_for(item["repo"]), item, owner, never, log)
        except (urllib.error.URLError, OSError, ValueError, KeyError, PermissionError) as e:
            log(f"~ night shift: suggestions on {item['repo']}#{item['pr']} skipped this pass: {e}")
            continue
        st["suggest_done"].append(key)
        if rec:
            st["suggest_watch"].append(rec)
    return lines
