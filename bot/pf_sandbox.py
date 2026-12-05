"""PF bot sandbox: try the Past Forever bot (pf_teammate.py) on made-up pull requests and questions, safely.

It runs the bot's real code with the real local model (LM Studio) and the real engine (node cli.js), but it never
talks to GitHub: each case's files are handed to the bot directly, and it has no GitHub key and no way to post. The
live bot keeps running; this only reads the same model.

For each broken example it reports: did the bot see it was broken, did it offer a fix, does the fix run, and does
the fix print what the contributor meant (the engine output of the case's "ref" program). For each question:
did it answer, and is the answer right. What the bot would have posted goes in a report file.

  python pf_sandbox.py                         every case in pf_sandbox_cases.json
  python pf_sandbox.py --only typo_shw         one case
  python pf_sandbox.py --clone path/to/past-forever --report sandbox_report.md

Needs Node and a copy of connabyss/past-forever (default: shelf_repos/past-forever next to this file).
"""

import argparse
import json
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pf_teammate as t  # noqa: E402

FAKE_SHA = "sandbox" + "0" * 33  # shows as `sandbox` in the comment


def want_of(clone, case):
    """The right output: what the engine prints for the case's ref program, or None if there's no ref."""
    if not case.get("ref"):
        return None
    ok, out = t.run_pf(clone, case["ref"])
    if not ok:
        raise ValueError(f"case {case['name']}: its ref program doesn't run: {out}")
    return out


def fake_pr(case):
    """A pull request that adds one example, served without GitHub."""
    path = f"examples/{case['name']}.txt"

    def gh_get(url, raw=False):
        if raw:
            return case["broken"]
        return [{"filename": path, "status": "added"}] if "page=1" in url else []
    return {"number": 0, "head": {"sha": FAKE_SHA}}, gh_get


def try_example(clone, url, case):
    want = want_of(clone, case)
    ran_ok, broken_out = t.run_pf(clone, case["broken"])
    pr, gh_get = fake_pr(case)
    seen, calls = {}, []
    real_run = t.run_pf

    def spy(cl, prog):  # the bot runs the sent program first; any later run is a fix it tried, even an unchanged one
        got = real_run(cl, prog)
        calls.append(prog)
        if len(calls) > 1:
            seen["fix"], seen["fix_out"], seen["fix_ok"] = prog, got[1], got[0]
        return got
    t.run_pf = spy
    try:
        body, why = t.check_pr(clone, url, gh_get, pr)
    finally:
        t.run_pf = real_run
    row = {"name": case["name"], "kind": "example", "broken_runs": ran_ok, "fix_tried": "fix" in seen,
           "fix_runs": bool(seen.get("fix_ok")), "fix_shown": bool(body and "A fix that does run" in body),
           "fix": seen.get("fix", ""), "fix_out": seen.get("fix_out", ""), "body": body or f"(quiet: {why})"}
    # a fix must print what was meant; with no fix tried, the program as sent must already print it
    row["right"] = None if want is None else (row["fix_runs"] and seen.get("fix_out") == want) or (
        ran_ok and not seen and broken_out == want)
    return row


def try_question(clone, url, case):
    want = want_of(clone, case)
    body, why = t.answer_question(clone, url, "", case["question"], "someone", invited=True)
    out = ""
    if body:
        out = body.split("Past Forever printed:")[1].split("```")[1].strip()
    row = {"name": case["name"], "kind": "question", "answered": body is not None, "out": out,
           "body": body or f"(quiet: {why})"}
    # no ref means the bot should stay quiet; with a ref, an answer must print exactly what the ref prints
    row["right"] = (body is None) if want is None else (body is not None and out == want)
    return row


def report(rows):
    ex = [r for r in rows if r["kind"] == "example"]
    qs = [r for r in rows if r["kind"] == "question"]
    broken = [r for r in ex if not r["broken_runs"]]
    lines = ["# PF bot sandbox report", "",
             f"Broken examples: {len(broken)}. Fix tried {sum(r['fix_tried'] for r in broken)}, "
             f"fix runs {sum(r['fix_runs'] for r in broken)}, "
             f"fix prints what was meant {sum(1 for r in broken if r['right'])} "
             f"(of {sum(1 for r in broken if r['right'] is not None)} with a known intent).",
             f"Questions: {len(qs)}. Answered {sum(r['answered'] for r in qs)}, right {sum(r['right'] for r in qs)}.",
             "", "| case | result |", "|---|---|"]
    for r in rows:
        if r["kind"] == "example":
            res = ("runs as sent" if r["broken_runs"] else
                   "no fix tried" if not r["fix_tried"] else
                   "fix doesn't run (not shown)" if not r["fix_runs"] else
                   "fix runs, prints what was meant" if r["right"] else
                   "fix runs, intent unknown" if r["right"] is None else "fix runs but prints something else")
        else:
            res = ("answered, right" if r["answered"] and r["right"] else "answered, WRONG" if r["answered"]
                   else "quiet (right)" if r["right"] else "quiet")
        lines.append(f"| {r['name']} | {res} |")
    lines += ["", "## What it would have posted", ""]
    for r in rows:
        lines += [f"### {r['name']}", "", r["body"].replace(t.MARK, "").strip(), ""]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Try the PF bot on made-up cases. Posts nothing.")
    ap.add_argument("--clone", default=str(HERE / "shelf_repos" / "past-forever"))
    ap.add_argument("--cases", default=str(HERE / "pf_sandbox_cases.json"))
    ap.add_argument("--report", default=str(HERE / "pf_sandbox_report.md"))
    ap.add_argument("--url", default="http://localhost:1234/v1")
    ap.add_argument("--only")
    args = ap.parse_args(argv)
    clone = Path(args.clone)
    if not (clone / "cli.js").exists():
        raise SystemExit(f"~ no Past Forever copy at {clone} (pass --clone)")
    try:
        urllib.request.urlopen(args.url + "/models", timeout=5).close()
    except OSError:
        raise SystemExit("~ LM Studio isn't answering. Start its server first (lms server start).") from None
    cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    rows = []
    for c in cases["examples"]:
        if not args.only or c["name"] == args.only:
            rows.append(try_example(clone, args.url, c))
            print(f"{c['name']}: done", flush=True)
    for c in cases["questions"]:
        if not args.only or c["name"] == args.only:
            rows.append(try_question(clone, args.url, c))
            print(f"{c['name']}: done", flush=True)
    text = report(rows)
    Path(args.report).write_text(text, encoding="utf-8")
    print("\n".join(text.splitlines()[2:4]))
    print(f"Report: {args.report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
