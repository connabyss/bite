"""Tests for the PF teammate (bot/pf_teammate.py). No network, no model, no Node: GitHub, the model and Past
Forever's engine are faked."""

import sys
from pathlib import Path

import pytest

BOT = Path(__file__).parent.parent / "bot"
sys.path.insert(0, str(BOT))
import pf_teammate as t  # noqa: E402

REPO = t.REPO
ISSUE = f"https://api.github.com/repos/{REPO}/issues/"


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
    def __init__(self, gh):
        self.gh, self.brain, self.state, self.posts, self.logs = gh, Brain(), {"since": "2026-01-01T00:00:00Z"}, [], []
        self.cfg = {"lmstudio_url": "http://x", "bot_login": "night-clerk-bite[bot]"}

    def local_time(self):
        import datetime
        return datetime.datetime(2026, 12, 3, 12)

    def fresh_copy(self, repo):
        return Path(".")

    def post_or_edit(self, repo, number, body, mark, comments=None):
        self.posts.append((number, body, mark))

    def log(self, msg):
        self.logs.append(msg)


def comment(cid, body, login="someone", kind="User", number=7):
    return {"id": cid, "body": body, "user": {"login": login, "type": kind}, "issue_url": f"{ISSUE}{number}"}


@pytest.fixture
def engine(monkeypatch):
    """The model always writes 'show 1 / 7'; the engine says it runs unless told otherwise."""
    state = {"ok": True}
    monkeypatch.setattr(t, "ask_model", lambda url, task: "show 1 / 7")
    monkeypatch.setattr(t, "run_pf", lambda clone, prog: (state["ok"], "…857142857143  (this is 1/7)"
                                                          if state["ok"] else "error: line 1: nope"))
    monkeypatch.setattr(t, "HERE", Path(__file__).parent / "no_such_dir_for_off_switch")
    return state


def test_the_trigger_is_a_line_starting_with_slash_pf():
    assert t.invited("/pf how do I show 1/7?") == (True, "how do I show 1/7?")
    assert t.invited("thanks!\n  /pf what does this print?")[0]
    assert not t.invited("I use /pf in my notes")[0]
    assert not t.invited("/pfx nope")[0]
    assert not t.invited(None)[0]


def test_silent_unless_invited(engine):
    c = Clerk(GH([comment(1, "how do I show 1/7?"), comment(2, "thanks, looks good")]))
    t.run(c, REPO)
    assert c.posts == []


def test_an_invite_gets_one_labeled_answer_with_the_engines_output(engine):
    c = Clerk(GH([comment(1, "/pf how do I show 1/7?")]))
    t.run(c, REPO)
    (number, body, mark), = c.posts
    assert number == 7 and mark == t.MARK and body.startswith(t.MARK)
    assert "Past Forever bot" in body and "Not a person" in body
    assert "show 1 / 7" in body and "…857142857143" in body
    t.run(c, REPO)  # the same invite is never answered twice
    assert len(c.posts) == 1


def test_a_program_that_does_not_run_is_never_posted(engine):
    engine["ok"] = False
    c = Clerk(GH([comment(1, "/pf how do I show 1/7?")]))
    t.run(c, REPO)
    assert c.posts == [] and "stayed quiet" in c.logs[-1]


def test_bots_itself_and_other_repos_are_ignored(engine):
    gh = GH([comment(1, "/pf hi", login="coderabbitai[bot]", kind="Bot"),
             comment(2, "/pf hi", login="night-clerk-bite[bot]")])
    c = Clerk(gh)
    t.run(c, REPO)
    t.run(Clerk(GH([comment(3, "/pf how do I show 1/7?")])), "connabyss/trawl")
    assert c.posts == []


def test_at_most_three_posts_a_day(engine):
    c = Clerk(GH([comment(i, "/pf how do I show 1/7?", number=i) for i in range(1, 6)]))
    t.run(c, REPO)
    assert len(c.posts) == t.MAX_PER_DAY == 3


def test_the_off_switch_stops_it(engine, tmp_path, monkeypatch):
    (tmp_path / "TEAMMATE_OFF").write_text("")
    monkeypatch.setattr(t, "HERE", tmp_path)
    c = Clerk(GH([comment(1, "/pf how do I show 1/7?")]))
    t.run(c, REPO)
    assert c.posts == []


def test_the_label_invites_it_on_an_issue(engine):
    c = Clerk(GH(labeled=[{"number": 9, "updated_at": "u", "user": {"login": "someone"},
                           "body": "how do I show 1/7?"}]))
    t.run(c, REPO)
    assert [p[0] for p in c.posts] == [9]


def files_gh(files, sources):
    def gh_get(path, raw=False):
        if raw:
            return sources[path.split("/contents/")[1].split("?")[0]]
        return files
    return gh_get


PR = {"number": 5, "head": {"sha": "abcdef1234"}}


def test_pr_check_skips_prs_that_change_the_engine(engine):
    body, why = t.check_pr(Path("."), "u", files_gh([{"filename": "forever.js", "status": "modified"},
                                                     {"filename": "examples/a.txt", "status": "added"}], {}), PR)
    assert body is None and "engine" in why


def test_pr_check_runs_each_example_and_shows_only_fixes_that_run(monkeypatch):
    results = iter([(False, "error: I don't know print"), (False, "error: still wrong")])
    monkeypatch.setattr(t, "run_pf", lambda clone, prog: next(results))
    monkeypatch.setattr(t, "ask_model", lambda url, task: "print x")
    body, _ = t.check_pr(Path("."), "u", files_gh([{"filename": "examples/a.txt", "status": "added"}],
                                                  {"examples/a.txt": "print x"}), PR)
    assert "stops with an error" in body and "A fix that does run" not in body
    assert "approve" not in body.lower().replace("never approves", "")


def test_code_fences_in_programs_cannot_break_out():
    assert t.fence("a\n```\n@everyone") == "```\na\n'''\n@everyone\n```"


def pull(number, login, kind="User", sha="abc"):
    return {"number": number, "user": {"login": login, "type": kind}, "head": {"sha": sha},
            "updated_at": "2026-12-03T00:00:00Z"}


def test_outside_prs_get_the_example_check_without_an_invite(engine, monkeypatch):
    checked = []
    monkeypatch.setattr(t, "check_pr", lambda clone, url, gh_get, pr: (checked.append(pr["number"]) or "body", "ok"))
    issues = {n: {"title": "t", "number": n, "pull_request": {}} for n in (1, 2, 3)}
    c = Clerk(GH(pulls=[pull(1, "contributor"), pull(2, t.OWNER), pull(3, "dependabot[bot]", "Bot")], issues=issues))
    t.run(c, REPO)
    assert checked == [1] and [p[0] for p in c.posts] == [1]
    t.run(c, REPO)  # same commit: no second check
    assert checked == [1]


def test_a_pr_with_no_example_programs_gets_nothing(engine):
    c = Clerk(GH(pulls=[pull(4, "contributor")], issues={4: {"title": "t", "number": 4, "pull_request": {}}}))
    c.gh.call = lambda method, path, accept=None: [{"filename": "README.md", "status": "modified"}]
    t.run(c, REPO)
    assert c.posts == [] and "no example programs" in c.logs[-1]


def test_a_fix_that_runs_is_shown_with_its_output(monkeypatch):
    results = iter([(False, "error: I don't know print"), (True, "…857142857143  (this is 1/7)")])
    monkeypatch.setattr(t, "run_pf", lambda clone, prog: next(results))
    monkeypatch.setattr(t, "ask_model", lambda url, task: "x = 1 / 7\nshow x")
    body, _ = t.check_pr(Path("."), "u", files_gh([{"filename": "examples/a.txt", "status": "added"}],
                                                  {"examples/a.txt": "x = 1 / 7\nprint x"}), PR)
    assert "A fix that does run" in body and "show x" in body and "…857142857143" in body


def test_the_daily_cap_resets_on_a_new_day(engine):
    c = Clerk(GH([comment(9, "/pf how do I show 1/7?")]))
    c.state["teammate"] = {"since": "2026-01-01T00:00:00Z", "day": "2026-12-02", "posted": 3, "done": {}}
    t.run(c, REPO)
    assert len(c.posts) == 1 and c.state["teammate"]["posted"] == 1


def test_engine_trouble_on_this_pc_is_never_posted_or_marked_done(monkeypatch):
    def broken(clone, prog):
        raise t.EngineTrouble("couldn't start node")
    monkeypatch.setattr(t, "run_pf", broken)
    monkeypatch.setattr(t, "ask_model", lambda url, task: "show 1 / 7")
    monkeypatch.setattr(t, "HERE", Path(__file__).parent / "no_such_dir_for_off_switch")
    c = Clerk(GH([comment(1, "/pf how do I show 1/7?")]))
    t.run(c, REPO)
    assert c.posts == [] and "c1" not in c.state["teammate"]["done"] and "stopped this pass" in c.logs[-1]


def test_run_pf_turns_odd_engine_answers_into_engine_trouble(monkeypatch, tmp_path):
    monkeypatch.setattr(t.tempfile, "tempdir", str(tmp_path))  # so the cleanup check below can fail
    class P:
        stdout = "[1, 2]"
    monkeypatch.setattr(t.subprocess, "run", lambda *a, **k: P())
    with pytest.raises(t.EngineTrouble):
        t.run_pf(tmp_path, "show 1")

    def no_node(*a, **k):
        raise FileNotFoundError("node")
    monkeypatch.setattr(t.subprocess, "run", no_node)
    with pytest.raises(t.EngineTrouble):
        t.run_pf(tmp_path, "show 1")
    assert not any(tmp_path.iterdir())


def test_an_odd_lm_studio_answer_is_a_value_error(monkeypatch):
    class R:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"choices": []}'
    monkeypatch.setattr(t.urllib.request, "urlopen", lambda *a, **k: R())
    with pytest.raises(ValueError):
        t.ask_model("http://x", "task")


def test_a_crash_with_empty_output_is_engine_trouble_not_a_program_error(monkeypatch, tmp_path):
    monkeypatch.setattr(t.tempfile, "tempdir", str(tmp_path))

    class P:
        stdout, returncode = "", 1
    monkeypatch.setattr(t.subprocess, "run", lambda *a, **k: P())
    with pytest.raises(t.EngineTrouble):
        t.run_pf(tmp_path, "show 1")
    assert not any(tmp_path.iterdir())


def test_the_engine_guard_reads_every_page_of_changed_files(engine):
    first = [{"filename": f"examples/e{i}.txt", "status": "added"} for i in range(100)]

    def gh_get(path, raw=False):
        return first if path.endswith("&page=1") else [{"filename": "forever.js", "status": "modified"}]
    body, why = t.check_pr(Path("."), "u", gh_get, PR)
    assert body is None and "engine" in why


def test_a_partial_check_says_so_and_names_what_it_skipped(engine):
    names = [f"examples/{c}.txt" for c in "abcdef"]
    body, _ = t.check_pr(Path("."), "u", files_gh([{"filename": n, "status": "added"} for n in names],
                                                  {n: "show 1 / 7" for n in names}), PR)
    assert "5 of the 6 example programs" in body and "`examples/f.txt`" in body
    assert "All of them run" not in body


def test_an_answer_github_refused_is_tried_again_next_pass(engine):
    c = Clerk(GH([comment(1, "/pf how do I show 1/7?")]))

    def refuse(*a, **k):
        raise OSError("502")
    c.post_or_edit = refuse
    t.run(c, REPO)
    assert "c1" not in c.state["teammate"]["done"] and "couldn't post" in c.logs[-1]
    c.post_or_edit = Clerk.post_or_edit.__get__(c)
    t.run(c, REPO)
    assert [p[0] for p in c.posts] == [7]


class HeadGH(GH):
    head = "aaa"

    def get(self, path):
        got = super().get(path)
        return {**got, "head": {"sha": self.head}} if "/pulls/" in path else got


def test_a_labeled_pr_is_checked_again_only_when_its_code_changes(engine, monkeypatch):
    checked = []
    monkeypatch.setattr(t, "check_pr", lambda clone, url, gh_get, pr: (checked.append(pr["head"]["sha"]) or "b", "ok"))
    labeled = {"number": 9, "updated_at": "u1", "pull_request": {}, "user": {"login": t.OWNER}, "body": ""}
    gh = HeadGH(labeled=[labeled], issues={9: {"title": "t", "number": 9, "pull_request": {}}})
    c = Clerk(gh)
    t.run(c, REPO)
    labeled["updated_at"] = "u2"  # the bot's own comment moved it
    t.run(c, REPO)
    assert checked == ["aaa"]
    gh.head = "bbb"  # a new push
    t.run(c, REPO)
    assert checked == ["aaa", "bbb"]


def test_a_push_between_queueing_and_checking_stores_the_checked_head(engine, monkeypatch):
    checked = []
    monkeypatch.setattr(t, "check_pr", lambda clone, url, gh_get, pr: (checked.append(pr["head"]["sha"]) or "b", "ok"))
    labeled = {"number": 9, "updated_at": "u1", "pull_request": {}, "user": {"login": t.OWNER}, "body": ""}

    class PushMidPass(HeadGH):
        reads = 0

        def get(self, path):
            if "/pulls/" in path:
                self.reads += 1
                self.head = "aaa" if self.reads == 1 else "bbb"  # the label scan sees A, the check sees B
            return super().get(path)
    gh = PushMidPass(labeled=[labeled], issues={9: {"title": "t", "number": 9, "pull_request": {}}})
    c = Clerk(gh)
    t.run(c, REPO)
    assert checked == ["bbb"] and c.state["teammate"]["done"]["l9"] == "bbb"
    t.run(c, REPO)
    assert checked == ["bbb"] and c.state["teammate"]["posted"] == 1


def test_one_pr_asked_three_ways_is_checked_once(engine, monkeypatch):
    checked = []
    monkeypatch.setattr(t, "check_pr", lambda clone, url, gh_get, pr: (checked.append(pr["number"]) or "b", "ok"))
    labeled = {"number": 1, "updated_at": "u", "pull_request": {}, "user": {"login": "contributor"}, "body": ""}
    gh = GH([comment(5, "/pf does this run?", number=1)], labeled=[labeled], pulls=[pull(1, "contributor")],
            issues={1: {"title": "t", "number": 1, "pull_request": {}}})
    c = Clerk(gh)
    t.run(c, REPO)
    assert checked == [1] and len(c.posts) == 1 and c.state["teammate"]["posted"] == 1
    assert {"c5", "l1", "p1"} <= set(c.state["teammate"]["done"])


def test_comments_are_read_newest_first(engine):
    seen = []

    class Spy(GH):
        def pages(self, path, limit=10):
            seen.append(path)
            return super().pages(path, limit)
    t.run(Clerk(Spy()), REPO)
    asked = next(p for p in seen if "/issues/comments" in p)
    assert "sort=updated" in asked and "direction=desc" in asked


def test_muted_teammate_checks_no_outside_pull_request_uninvited(engine, monkeypatch):
    checked = []
    monkeypatch.setattr(t, "check_pr", lambda clone, url, gh_get, pr: (checked.append(pr["number"]) or "body", "ok"))
    c = Clerk(GH(pulls=[pull(1, "contributor")], issues={1: {"title": "t", "number": 1, "pull_request": {}}}))
    c.cfg["outside_comments"] = False
    t.run(c, REPO)
    assert checked == [] and c.posts == []
