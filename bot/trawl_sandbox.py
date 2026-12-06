"""Trawl bot sandbox: try the Trawl bot (trawl_teammate.py) on made-up pull requests and questions, safely.
The same idea as pf_sandbox.py: the bot's real code, the real local model and real Trawl, but no GitHub at all (no
key, no way to post). Cases live in trawl_sandbox_cases.json; the report goes to trawl_sandbox_report.md.

  python trawl_sandbox.py                      every case
  python trawl_sandbox.py --only use_numbers_missing   one case
  python trawl_sandbox.py --clone path/to/trawl

Needs a copy of connabyss/trawl (default: shelf_repos/trawl next to this file) and LM Studio running.
"""

import argparse
import json
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pf_sandbox  # noqa: E402  (its report table works for any bot)
import trawl_teammate as t  # noqa: E402

FAKE_SHA = pf_sandbox.FAKE_SHA


def want_of(clone, case):
    if not case.get("ref"):
        return None
    ok, out = t.run_code(clone, case["ref"])
    if ok is None:  # the ref hit the time or output limit: no answer to score against
        raise HitLimit(out)
    if not ok:
        raise ValueError(f"case {case['name']}: its ref program doesn't run: {out}")
    return out


class HitLimit(Exception):
    """A run went past the time or output limit, so the case can't be scored."""


def not_checked(case, why):
    return {"name": case["name"], "kind": "slow", "body": f"(not checked: {why})"}


def fake_pr(case):
    path = f"examples/{case['name']}.trawl"

    def gh_get(url, raw=False):
        if raw:
            return case["broken"]
        return [{"filename": path, "status": "added"}] if "page=1" in url else []
    return {"number": 0, "head": {"sha": FAKE_SHA}}, gh_get


def try_example(clone, url, model, case):
    try:
        want = want_of(clone, case)
    except HitLimit as e:
        return not_checked(case, f"its ref {e}")
    pr, gh_get = fake_pr(case)
    seen, first = {}, []
    real_run = t.run_code

    def spy(cl, prog, *a, **k):  # the first run is the program as sent (scored as check_pr saw it); the last later
        got = real_run(cl, prog, *a, **k)  # one is the fix it ended with
        if not first:
            first.append(got)
        else:
            seen["fix"], seen["fix_out"], seen["fix_ok"] = prog, got[1], got[0]
        return got
    t.run_code = spy
    try:
        body, why = t.check_pr(clone, url, model, gh_get, pr)
    finally:
        t.run_code = real_run
    ran_ok, broken_out = first[0] if first else (None, why)
    if ran_ok is None:  # too slow or too loud to judge: reported apart, never counted as broken
        return not_checked(case, broken_out)
    row = {"name": case["name"], "kind": "example", "broken_runs": bool(ran_ok), "fix_tried": "fix" in seen,
           "fix_limit": "fix" in seen and seen["fix_ok"] is None,  # the fix hit a limit: no verdict on the fix
           "fix_runs": seen.get("fix_ok") is True, "fix_shown": bool(body and "A fix that does run" in body),
           "fix": seen.get("fix", ""), "fix_out": seen.get("fix_out", ""), "body": body or f"(quiet: {why})"}
    row["right"] = None if want is None or row["fix_limit"] else (row["fix_runs"] and seen.get("fix_out") == want) or (
        bool(ran_ok) and not seen and broken_out == want)
    return row


def try_question(clone, url, model, case):
    try:
        want = want_of(clone, case)
    except HitLimit as e:
        return not_checked(case, f"its ref {e}")
    last, real_run = {}, t.run_code

    def spy(*a, **k):  # score Trawl's full output, not the comment's shortened copy of it
        last["got"] = real_run(*a, **k)
        return last["got"]
    t.run_code = spy
    try:
        body, why = t.answer_question(clone, url, model, case["question"], "someone")
    finally:
        t.run_code = real_run
    out = last["got"][1] if body else ""
    row = {"name": case["name"], "kind": "question", "answered": body is not None, "out": out,
           "body": body or f"(quiet: {why})"}
    row["right"] = (body is None) if want is None else (body is not None and out == want)
    return row


def report(rows):
    slow = [r["name"] for r in rows if r["kind"] == "slow"]
    text = pf_sandbox.report([r for r in rows if r["kind"] != "slow"]).replace(
        "# PF bot sandbox report", "# Trawl bot sandbox report", 1).replace(t.MARK, "")
    if slow:
        head, rest = text.split("\n\n", 1)
        text = f"{head}\n\nNot checked (past the time or output limit, so not scored): {', '.join(slow)}.\n\n{rest}"
    for r in rows:  # a broken example stays counted; only its fix is unjudged
        if r.get("fix_limit"):
            text = text.replace(f"| {r['name']} | fix doesn't run (not shown) |",
                                f"| {r['name']} | fix hit the time or output limit (not checked, not shown) |", 1)
    return text


def main(argv=None):
    ap = argparse.ArgumentParser(description="Try the Trawl bot on made-up cases. Posts nothing.")
    ap.add_argument("--clone", default=str(HERE / "shelf_repos" / "trawl"))
    ap.add_argument("--cases", default=str(HERE / "trawl_sandbox_cases.json"))
    ap.add_argument("--report", default=str(HERE / "trawl_sandbox_report.md"))
    ap.add_argument("--url", default="http://localhost:1234/v1")
    ap.add_argument("--model", default="openai/gpt-oss-20b")
    ap.add_argument("--only")
    args = ap.parse_args(argv)
    clone = Path(args.clone)
    if not (clone / "trawl").is_dir():
        raise SystemExit(f"~ no Trawl copy at {clone} (pass --clone)")
    try:
        urllib.request.urlopen(args.url + "/models", timeout=5).close()
    except OSError:
        raise SystemExit("~ LM Studio isn't answering. Start its server first (lms server start).") from None
    cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    rows = []
    for c in cases["examples"]:
        if not args.only or c["name"] == args.only:
            rows.append(try_example(clone, args.url, args.model, c))
            print(f"{c['name']}: done", flush=True)
    for c in cases["questions"]:
        if not args.only or c["name"] == args.only:
            rows.append(try_question(clone, args.url, args.model, c))
            print(f"{c['name']}: done", flush=True)
    text = report(rows)
    Path(args.report).write_text(text, encoding="utf-8")
    print("\n".join(text.splitlines()[2:4]))
    print(f"Report: {args.report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
