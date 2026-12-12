"""Tests for the Trawl teammate (bot/trawl_teammate.py) and its sandbox. No network, no model: GitHub and the model
are faked. One test runs real Trawl on a tiny fake copy of the repo (a stand-in `trawl` package), no Node needed."""

import json
import sys
from pathlib import Path

import pytest

BOT = Path(__file__).parent.parent / "bot"
sys.path.insert(0, str(BOT))
import trawl_teammate as t  # noqa: E402
import trawl_sandbox as sb  # noqa: E402

REPO = t.REPO
ISSUE = f"https://api.github.com/repos/{REPO}/issues/"
GOOD = {": p? prime ;\n2 1000 sweep p? .": "168", "use numbers\n28 sigma .": "56"}


class Brain:
    def local_up(self):
        return True


class GH:
    def __init__(self, comments=(), labeled=(), issues=None, pulls=()):
        self.comments, self.labeled, self.issues, self.pulls = list(comments), list(labeled), issues or {}, list(pulls)

    def pages(self, path, limit=10):
        if "/pulls?" in path:
            return self.pulls
        if "/issues/comments" in path:
            return self.comments
        if "labels=" in path:
            return self.labeled
        return []

    def get(self, path):
        if "/pulls/" in path:
            return {"number": int(path.rsplit("/", 1)[1]), "head": {"sha": "abc"}}
        return self.issues.get(int(path.rsplit("/", 1)[1]), {"title": "t", "number": 1})

    def call(self, method, path, accept=None):
        raise AssertionError("not expected in this test")


class Clerk:
    def __init__(self, gh, jobs=None):
        self.gh, self.brain, self.state, self.posts, self.logs = gh, Brain(), {"since": "2026-01-01T00:00:00Z"}, [], []
        self.cfg = {"lmstudio_url": "http://x", "bot_login": "night-clerk-bite[bot]", "lmstudio_model": "m",
                    "jobs": jobs or {"trawl_teammate": True}}

    def local_time(self):
        import datetime
        return datetime.datetime(2026, 12, 6, 12)

    def fresh_copy(self, repo):
        return Path(".")

    def post_or_edit(self, repo, number, body, mark, comments=None):
        self.posts.append((number, body, mark))

    def log(self, msg):
        self.logs.append(msg)


def comment(cid, body, login="someone", kind="User", number=7):
    return {"id": cid, "body": body, "user": {"login": login, "type": kind}, "issue_url": f"{ISSUE}{number}"}


@pytest.fixture
def fake(monkeypatch, tmp_path):
    """The model answers from a queue (last answer repeats); Trawl runs programs in GOOD and errors on the rest."""
    state = {"answers": [": p? prime ;\n2 1000 sweep p? ."], "asked": []}

    def ask(url, model, system, task):
        state["asked"].append(task)
        return state["answers"].pop(0) if len(state["answers"]) > 1 else state["answers"][0]
    monkeypatch.setattr(t, "ask_model", ask)
    monkeypatch.setattr(t, "docs", lambda clone: "docs")
    monkeypatch.setattr(t, "run_code", lambda clone, prog, folder="examples", timeout=60:
                        (True, GOOD[prog.strip()]) if prog.strip() in GOOD else
                        (None, "didn't finish") if prog.strip() == "slow" else
                        (False, "~ program.trawl:1: nobody in the sea knows the word `sigma`."))
    monkeypatch.setattr(t, "HERE", tmp_path)
    return state


def test_the_trigger_is_a_line_starting_with_slash_trawl():
    assert t.invited("/trawl how do I count primes?") == (True, "how do I count primes?")
    assert not t.invited("I like /trawl")[0] and not t.invited("/trawler hi")[0] and not t.invited(None)[0]


def test_silent_unless_invited(fake):
    c = Clerk(GH([comment(1, "how do I count primes below 1000?")]))
    t.run(c, REPO)
    assert c.posts == []


def test_an_invite_gets_one_labeled_answer_with_trawls_output(fake):
    c = Clerk(GH([comment(1, "/trawl how do I count the primes below 1000?")]))
    t.run(c, REPO)
    (number, body, mark), = c.posts
    assert number == 7 and mark == t.MARK and "Trawl bot" in body and "Not a person" in body and "168" in body
    t.run(c, REPO)
    assert len(c.posts) == 1


def test_an_error_gets_one_retry_with_the_error_shown(fake):
    fake["answers"] = ["28 sigma .", "use numbers\n28 sigma ."]
    body, _ = t.answer_question(Path("."), "u", "m", "what's the sum of the divisors of 28?", "x")
    assert "56" in body and "nobody in the sea knows the word" in fake["asked"][1]


def test_a_program_that_never_runs_is_never_posted(fake):
    fake["answers"] = ["28 sigma ."]
    c = Clerk(GH([comment(1, "/trawl what's the sum of the divisors of 28?")]))
    t.run(c, REPO)
    assert c.posts == [] and "stayed quiet" in c.logs[-1] and len(fake["asked"]) == 2


def test_off_topic_invites_get_nothing(fake):
    body, why = t.answer_question(Path("."), "u", "m", "Can u confirm its still open", "x")
    assert body is None and fake["asked"] == []


def test_bots_itself_other_repos_off_switch_and_daily_cap(fake, tmp_path):
    c = Clerk(GH([comment(1, "/trawl count primes?", login="coderabbitai[bot]", kind="Bot"),
                  comment(2, "/trawl count primes?", login="night-clerk-bite[bot]")]))
    t.run(c, REPO)
    t.run(Clerk(GH([comment(3, "/trawl count primes?")])), "connabyss/past-forever")
    assert c.posts == []
    many = Clerk(GH([comment(i, "/trawl count primes?", number=i) for i in range(1, 6)]))
    t.run(many, REPO)
    assert len(many.posts) == t.MAX_PER_DAY
    (tmp_path / t.OFF).write_text("", encoding="utf-8")
    off = Clerk(GH([comment(9, "/trawl count primes?")]))
    t.run(off, REPO)
    assert off.posts == [] and not t.answers(off)


def files_gh(files, sources):
    def gh_get(path, raw=False):
        if raw:
            return sources[path.split("/contents/")[1].split("?")[0]]
        return files if "page=1" in path else []
    return gh_get


PR = {"number": 5, "head": {"sha": "abcdef1234"}}


def test_pr_check_skips_prs_that_change_trawl_itself(fake):
    body, why = t.check_pr(Path("."), "u", "m", files_gh([{"filename": "trawl/interp.py", "status": "modified"},
                                                          {"filename": "examples/a.trawl", "status": "added"}], {}), PR)
    assert body is None and "Trawl itself" in why


def test_pr_check_shows_a_fix_only_if_it_runs(fake):
    fake["answers"] = ["28 sigma .", "use numbers\n28 sigma ."]
    body, _ = t.check_pr(Path("."), "u", "m", files_gh([{"filename": "examples/a.trawl", "status": "added"}],
                                                       {"examples/a.trawl": "28 sigma ."}), PR)
    assert "stops with an error" in body and "A fix that does run" in body and "56" in body
    fake["answers"] = ["still broken"]
    body, _ = t.check_pr(Path("."), "u", "m", files_gh([{"filename": "examples/a.trawl", "status": "added"}],
                                                       {"examples/a.trawl": "28 sigma ."}), PR)
    assert "A fix that does run" not in body


def test_a_slow_example_is_named_not_called_broken(fake):
    body, _ = t.check_pr(Path("."), "u", "m", files_gh([{"filename": "examples/a.trawl", "status": "added"},
                                                        {"filename": "examples/hunt.trawl", "status": "added"}],
                                                       {"examples/a.trawl": "use numbers\n28 sigma .",
                                                        "examples/hunt.trawl": "slow"}), PR)
    assert "It runs." in body and "not checked: `examples/hunt.trawl`" in body
    only_slow, why = t.check_pr(Path("."), "u", "m", files_gh([{"filename": "examples/hunt.trawl", "status": "added"}],
                                                              {"examples/hunt.trawl": "slow"}), PR)
    assert "none finished" in only_slow and "not checked: `examples/hunt.trawl`" in only_slow and "run." not in only_slow


def test_outside_prs_are_checked_without_an_invite(fake, monkeypatch):
    checked = []
    monkeypatch.setattr(t, "check_pr", lambda clone, url, model, gh_get, pr: (checked.append(pr["number"]) or "b", "ok"))
    pulls = [{"number": n, "user": {"login": who, "type": kind}, "head": {"sha": "abc"},
              "updated_at": "2026-12-06T00:00:00Z"} for n, who, kind in
             ((1, "contributor", "User"), (2, t.OWNER, "User"), (3, "dependabot[bot]", "Bot"))]
    c = Clerk(GH(pulls=pulls, issues={n: {"title": "t", "number": n, "pull_request": {}} for n in (1, 2, 3)}))
    t.run(c, REPO)
    assert checked == [1]


def test_real_trawl_runs_from_the_examples_folder(tmp_path):
    """run_code with a stand-in trawl package: shows the folder, the timeout and the hidden temp-file name."""
    pkg = tmp_path / "trawl"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "__main__.py").write_text(
        "import sys, pathlib, time\nsrc = pathlib.Path(sys.argv[2]).read_text(encoding='utf-8')\n"
        "if 'sleep' in src: time.sleep(5)\n"
        "if 'loud' in src: sys.stdout.write('x' * 65536 * 4); sys.exit(0)\n"  # 262 KB, nothing after, exits fine
        "if 'chatty' in src: sys.stdout.write('x' * 65536 * 3)\n"  # 197 KB: under the limit
        "if 'bad' in src: sys.stderr.write('~ ' + sys.argv[2] + ':1: nope\\n'); sys.exit(1)\n"
        "print(pathlib.Path(sys.argv[2]).parent.name)\n", encoding="utf-8")
    (tmp_path / "examples").mkdir()
    assert t.run_code(tmp_path, "ok") == (True, "examples")
    ok, out = t.run_code(tmp_path, "bad")
    assert ok is False and "program.trawl" in out and "_bot_" not in out
    assert t.run_code(tmp_path, "sleep", timeout=1)[0] is None
    ok, why = t.run_code(tmp_path, "loud", timeout=10)  # past MAX_OUTPUT: not checked, even though it exits fine
    assert ok is None and "KB" in why
    ok, out = t.run_code(tmp_path, "chatty", timeout=10)
    assert ok is True and len(out) > 196_000
    assert not list((tmp_path / "examples").iterdir())  # temp files cleaned up


def test_sandbox_scores_a_fix_against_the_ref(fake):
    fake["answers"] = ["use numbers\n28 sigma ."]
    row = sb.try_example(Path("."), "u", "m", {"name": "x", "broken": "28 sigma .", "ref": "use numbers\n28 sigma ."})
    assert row["fix_runs"] and row["right"] is True and "Trawl bot sandbox report" in sb.report([row])


def test_sandbox_scores_full_output_not_the_shortened_comment(fake, monkeypatch):
    long = " ".join(str(n) for n in range(1, 700))  # longer than the 1500 characters a comment shows
    monkeypatch.setattr(t, "run_code", lambda *a, **k: (True, long))
    row = sb.try_question(Path("."), "u", "m", {"name": "q", "question": "print the numbers 1 to 699", "ref": "x"})
    assert len(long) > 1500 and row["out"] == long and row["right"] is True


def test_sandbox_never_counts_a_slow_example_as_broken(monkeypatch):
    monkeypatch.setattr(t, "run_code", lambda *a, **k: (None, "didn't finish in 60 seconds"))
    row = sb.try_example(Path("."), "u", "m", {"name": "hunt", "broken": "slow"})
    text = sb.report([row])
    assert "Broken examples: 0" in text and "Not checked" in text and "hunt" in text


def test_invites_are_read_past_the_first_page(fake):
    class Paged(GH):
        def pages(self, path, limit=10):
            if "/pulls?" not in path:
                assert limit > 1, path
            return super().pages(path, limit)
    t.run(Clerk(Paged([comment(1, "/trawl count primes?")])), REPO)


def test_sandbox_cases_are_well_formed_and_it_cannot_post():
    cases = json.loads((BOT / "trawl_sandbox_cases.json").read_text(encoding="utf-8"))
    names = [c["name"] for c in cases["examples"] + cases["questions"]]
    assert len(names) == len(set(names))
    src = (BOT / "trawl_sandbox.py").read_text(encoding="utf-8")
    assert "night_clerk" not in src and "GitHub(" not in src and "post_or_edit" not in src


def test_trawl_starter_issues_mention_slash_trawl_only_while_the_bot_answers():
    import starter_shelf
    idea = {"hook": "h", "topic": "t", "python": "1", "bonus": "b"}
    assert "Comment `/trawl`" in starter_shelf.trawl_body("s", idea, "1", True)
    assert "Comment `/trawl`" not in starter_shelf.trawl_body("s", idea, "1", False)


def test_a_rename_out_of_trawl_still_counts_as_an_engine_change(fake):
    files = [{"filename": "old_interp.py", "previous_filename": "trawl/interp.py", "status": "renamed"},
             {"filename": "examples/a.trawl", "status": "added"}]
    body, why = t.check_pr(Path("."), "u", "m", files_gh(files, {}), PR)
    assert body is None and "Trawl itself" in why


def test_example_paths_are_url_encoded(fake):
    asked = []

    def gh_get(path, raw=False):
        if raw:
            asked.append(path)
            return "use numbers\n28 sigma ."
        return [{"filename": "examples/my #1.trawl", "status": "added"}] if "page=1" in path else []
    t.check_pr(Path("."), "u", "m", gh_get, PR)
    assert asked == ["/repos/connabyss/trawl/contents/examples/my%20%231.trawl?ref=abcdef1234"]


def test_a_labeled_issue_with_only_a_title_gets_answered(fake):
    it = {"number": 8, "title": "How do I count the primes below 1000?", "body": None, "user": {"login": "x"}}
    c = Clerk(GH(labeled=[it], issues={8: it}))
    t.run(c, REPO)
    assert [p[0] for p in c.posts] == [8] and "count the primes" in fake["asked"][0]


def test_sandbox_ref_or_fix_at_a_limit_is_not_scored(fake, monkeypatch):
    runs = {"ref": (None, "didn't finish in 60 seconds")}
    monkeypatch.setattr(t, "run_code", lambda clone, prog, *a, **k: runs.get(prog, (False, "~ broken")))
    case = {"name": "x", "broken": "bad", "ref": "ref"}
    assert sb.try_example(Path("."), "u", "m", case)["kind"] == "slow"
    assert sb.try_question(Path("."), "u", "m", {"name": "q", "question": "count primes", "ref": "ref"})["kind"] == "slow"
    runs.update(ref=(True, "56"), fix=(None, "didn't finish in 60 seconds"))
    fake["answers"] = ["fix"]
    row = sb.try_example(Path("."), "u", "m", case)
    text = sb.report([row])
    assert row["kind"] == "example" and row["right"] is None and "Broken examples: 1" in text
    assert "| x | fix hit the time or output limit (not checked, not shown) |" in text


def test_sandbox_scores_the_run_check_pr_saw(fake, monkeypatch):
    seq = iter([(True, "56")])  # one result only: a second run of the same program would raise StopIteration
    monkeypatch.setattr(t, "run_code", lambda *a, **k: next(seq))
    row = sb.try_example(Path("."), "u", "m", {"name": "x", "broken": "fine"})
    assert row["broken_runs"] and not row["fix_tried"]


def test_a_labeled_outside_pr_is_checked_once_per_commit(fake, monkeypatch):
    checked = []
    monkeypatch.setattr(t, "check_pr", lambda clone, url, model, gh_get, pr: (checked.append(pr["number"]) or "b", "ok"))
    pr = {"number": 4, "user": {"login": "contributor", "type": "User"}, "head": {"sha": "abc"},
          "updated_at": "2026-12-06T00:00:00Z"}
    it = {"number": 4, "title": "t", "body": "", "user": {"login": "contributor"}, "pull_request": {}}
    c = Clerk(GH(labeled=[it], pulls=[pr], issues={4: it}))
    c.state["trawl_teammate"] = {"day": "2026-12-06", "posted": t.MAX_PER_DAY - 1}
    t.run(c, REPO)
    c.state["trawl_teammate"]["day"] = "2026-12-05"  # next day: the same commit must not be checked again
    t.run(c, REPO)
    assert checked == [4]


def test_muted_teammate_checks_no_outside_pull_request_uninvited(fake, monkeypatch):
    checked = []
    monkeypatch.setattr(t, "check_pr", lambda clone, url, model, gh_get, pr: (checked.append(pr["number"]) or "b", "ok"))
    pulls = [{"number": 1, "user": {"login": "contributor", "type": "User"}, "head": {"sha": "abc"},
              "updated_at": "2026-12-06T00:00:00Z"}]
    c = Clerk(GH(pulls=pulls, issues={1: {"title": "t", "number": 1, "pull_request": {}}}))
    c.cfg["outside_comments"] = False
    t.run(c, REPO)
    assert checked == [] and c.posts == []
