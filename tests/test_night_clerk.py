"""Tests for Night Clerk (bot/night_clerk.py), CH's explainer bot. No key, no network: GitHub and the models are faked."""

import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("night_clerk", Path(__file__).parent.parent / "bot" / "night_clerk.py")
nc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nc)

NOW = 1_800_000_000  # 2027-01-15 08:00 UTC
SINCE = nc.iso(NOW - 3600)
NEW = nc.iso(NOW - 60)
OLD = nc.iso(NOW - 3 * 86400)
GOOD = {"what": "It adds a check for empty lists. Before, an empty list crashed the program.",
        "why": "People hit the crash on new repos.",
        "learn": "Check the empty case first: it's the input code most often forgets."}


class FakeGitHub:
    def __init__(self, pulls=(), closed=(), files=None, issues=(), comments=None):
        self.pulls, self.closed, self.files, self.issues = list(pulls), list(closed), files or {}, list(issues)
        self.comments = comments or {}
        self.writes = []

    def pages(self, path, limit=10):
        if path.endswith("/pulls?state=open"):
            return self.pulls
        if "/pulls?state=all" in path:
            return self.pulls + self.closed
        if "/pulls?state=closed" in path:
            return self.closed
        if "/files" in path:
            return self.files[int(path.split("/pulls/")[1].split("/")[0])]
        if "/issues?" in path:
            return self.issues
        if path.endswith("/comments"):
            return self.comments.get(int(path.split("/issues/")[1].split("/")[0]), [])
        raise AssertionError(path)

    def get(self, path):
        raise AssertionError(path)

    def post(self, path, data):
        assert nc.write_allowed("POST", path), path
        self.writes.append(("POST", path, data))
        return {"number": 300}

    def patch(self, path, data):
        assert nc.write_allowed("PATCH", path), path
        self.writes.append(("PATCH", path, data))


class FakeBrain:
    def __init__(self, local=None, claude=None, up=True, claude_ready=False, cost=0.05):
        self.local_answer = GOOD if local is None else local
        self.claude_answer = GOOD if claude is None else claude
        self.up, self.ready, self.cost = up, claude_ready, cost
        self.calls = []

    def local_up(self):
        return self.up

    def local(self, system, user, schema):
        self.calls.append(("local", user))
        return self.local_answer

    def claude_ready(self):
        return self.ready

    def claude(self, system, user):
        self.calls.append(("claude", user))
        return self.claude_answer, self.cost


def pr(number=7, sha="abc1234def", title="feat: thing", created=NEW, login="connabyss", **kw):
    return {"number": number, "head": {"sha": sha}, "title": title, "body": "", "draft": False,
            "user": {"login": login}, "created_at": created, "updated_at": created, **kw}


def f(name, patch="@@ -1 +1 @@\n-a\n+b"):
    return {"filename": name, "patch": patch}


def state(**kw):
    s = nc.new_state(NOW - 3600)
    s.update(kw)
    return s


def clerk(gh, brain=None, st=None, **cfg):
    jobs = cfg.pop("jobs", {"explain": True, "label": True, "digest": False})
    conf = {**nc.DEFAULTS, "dry_run": False, "utc_offset_hours": 0, "jobs": jobs, **cfg}
    return nc.Clerk(conf, gh, brain or FakeBrain(), st or state(), NOW, log=lambda m: None)


# ------------------------------------------------------------ never merges

@pytest.mark.parametrize("method,path", [
    ("PUT", "/repos/connabyss/bite/pulls/7/merge"),
    ("POST", "/repos/connabyss/bite/pulls/7/reviews"),
    ("PATCH", "/repos/connabyss/bite/pulls/7"),
    ("PATCH", "/repos/connabyss/bite/issues/7"),
    ("PUT", "/repos/connabyss/bite/contents/bite.py"),
    ("POST", "/repos/connabyss/bite/git/refs"),
    ("DELETE", "/repos/connabyss/bite/issues/comments/5"),
    ("POST", "/repos/connabyss/bite/issues/7/comments/../../pulls/7/merge"),
])
def test_only_comments_labels_and_the_ledger_get_through(method, path):
    assert not nc.write_allowed(method, path)
    with pytest.raises(PermissionError):
        nc.GitHub("t").call(method, path, {})


def test_comments_labels_ledger_and_token_are_allowed():
    assert nc.write_allowed("POST", "/repos/connabyss/bite/issues/7/comments")
    assert nc.write_allowed("PATCH", "/repos/connabyss/bite/issues/comments/99")
    assert nc.write_allowed("POST", "/repos/connabyss/bite/issues/7/labels")
    assert nc.write_allowed("POST", "/repos/connabyss/bite/issues")
    assert nc.write_allowed("POST", "/app/installations/12/access_tokens")


# ------------------------------------------------------------ explanations

def test_new_pull_request_gets_one_plain_words_note():
    gh = FakeGitHub(pulls=[pr()], files={7: [f("recent.py")]})
    c = clerk(gh)
    c.run()
    [(method, path, data)] = gh.writes
    assert (method, path) == ("POST", "/repos/connabyss/bite/issues/7/comments")
    body = data["body"]
    assert body.startswith(nc.MARK) and "ledger entry for `abc1234`" in body
    assert "**What changed:** It adds a check for empty lists." in body
    assert "**Why:** People hit the crash" in body and "**One thing to learn:** Check the empty case" in body
    assert "isn't a review" in body and "never merges" in body
    assert c.state["explained"]["connabyss/bite#7"] == "abc1234def"
    assert c.state["entries"]["7"]["learn"].startswith("Check the empty case")


def test_no_test_or_rule_checks_that_is_bites_job():
    gh = FakeGitHub(pulls=[pr(title="fix: no test here")], files={7: [f("recent.py")]})
    clerk(gh).run()
    body = gh.writes[0][2]["body"]
    assert "tests/" not in body and "House rules" not in body


def test_model_text_cannot_ping_link_or_inject_html():
    sneaky = {"what": "ask @someone <img src=x> see https://evil.example/x " + "z" * 900,
              "why": "because", "learn": "things"}
    gh = FakeGitHub(pulls=[pr()], files={7: [f("a.py")]})
    clerk(gh, FakeBrain(local=sneaky)).run()
    body = gh.writes[0][2]["body"]
    assert "@someone" not in body and "@​someone" in body
    assert "<img" not in body and "evil.example" not in body
    assert "z" * 700 not in body


def test_long_dashes_are_swapped_for_plain_ones():
    gh = FakeGitHub(pulls=[pr()], files={7: [f("a.py")]})
    clerk(gh, FakeBrain(local={**GOOD, "learn": "Pin it\u2014small rules work."})).run()
    assert "Pin it - small rules work." in gh.writes[0][2]["body"]


def test_an_answer_missing_a_part_is_not_posted_and_retried_later():
    gh = FakeGitHub(pulls=[pr()], files={7: [f("a.py")]})
    c = clerk(gh, FakeBrain(local={"what": "x", "why": "", "learn": "y"}))
    c.run()
    assert gh.writes == [] and "connabyss/bite#7" not in c.state["explained"]


def test_same_commit_is_not_explained_twice():
    gh = FakeGitHub(pulls=[pr()], files={7: [f("recent.py")]})
    c = clerk(gh)
    c.run()
    c.run()
    assert len(gh.writes) == 1


def test_new_commit_edits_its_own_note_not_a_look_alike():
    mine = {"id": 55, "user": {"login": "night-clerk-bite[bot]"}, "body": nc.MARK + "\nold"}
    fake = {"id": 56, "user": {"login": "mallory"}, "body": nc.MARK + "\nlook-alike"}
    gh = FakeGitHub(pulls=[pr(sha="ffff000")], files={7: [f("recent.py")]}, comments={7: [fake, mine]})
    clerk(gh, st=state(explained={"connabyss/bite#7": "abc1234def"})).run()
    assert [(m, p) for m, p, _ in gh.writes] == [("PATCH", "/repos/connabyss/bite/issues/comments/55")]


def test_drafts_dependabot_and_untouched_old_prs_are_skipped():
    gh = FakeGitHub(pulls=[pr(1, draft=True), pr(2, login="dependabot[bot]"), pr(3, created=OLD)],
                    files={1: [f("a.py")], 2: [f("a.py")], 3: [f("a.py")]})
    clerk(gh).run()
    assert gh.writes == []


def test_lm_studio_asleep_means_try_later_not_skip():
    gh = FakeGitHub(pulls=[pr()], files={7: [f("recent.py")]})
    c = clerk(gh, FakeBrain(up=False))
    c.run()
    assert gh.writes == [] and "connabyss/bite#7" not in c.state["explained"]
    c.brain.up = True
    c.run()
    assert len(gh.writes) == 1


# ------------------------------------------------------------ routing and the spending cap

def test_small_diff_stays_local_even_when_claude_is_ready():
    gh = FakeGitHub(pulls=[pr()], files={7: [f(".github/workflows/tests.yml")]})
    brain = FakeBrain(claude_ready=True)
    clerk(gh, brain).run()
    assert [k for k, _ in brain.calls] == ["local"]


def test_long_diff_goes_to_claude_and_is_counted():
    gh = FakeGitHub(pulls=[pr()], files={7: [f("recent.py", "+x" * 20000)]})
    brain = FakeBrain(claude_ready=True, cost=0.12)
    c = clerk(gh, brain)
    c.run()
    assert [k for k, _ in brain.calls] == ["claude"]
    assert c.spent() == pytest.approx(0.12)
    assert "Written by Claude" in gh.writes[0][2]["body"]


def test_long_diff_over_the_cap_falls_back_to_the_description():
    gh = FakeGitHub(pulls=[pr()], files={7: [f("recent.py", "+x" * 20000)]})
    brain = FakeBrain(claude_ready=True)
    c = clerk(gh, brain, st=state(spend={nc.month(NOW): 3.0}))
    c.run()
    [(kind, prompt)] = brain.calls
    assert kind == "local" and "+x+x" not in prompt and "recent.py" in prompt
    assert "reading only the description and file list" in gh.writes[0][2]["body"]


def test_claude_error_falls_back_to_local():
    class Broken(FakeBrain):
        def claude(self, system, user):
            raise RuntimeError("overloaded")
    gh = FakeGitHub(pulls=[pr()], files={7: [f("recent.py", "+x" * 20000)]})
    clerk(gh, Broken(claude_ready=True)).run()
    assert "a local model" in gh.writes[0][2]["body"]


def test_parse_json_finds_the_object_inside_words():
    assert nc.parse_json('Sure!\n```json\n{"what": "}", "why": "a", "learn": "b"}\n```') == \
        {"what": "}", "why": "a", "learn": "b"}
    with pytest.raises(ValueError):
        nc.parse_json("no json here")


# ------------------------------------------------------------ the morning digest

DIGEST = {"explain": False, "label": False, "digest": True}


def busy_night():
    entries = {"7": {"what": GOOD["what"], "learn": GOOD["learn"]}}
    merged = [pr(7, title="fix: empty lists", merged_at=NEW), pr(5, title="old one", merged_at=OLD)]
    issue = {"number": 9, "title": "crash @someone", "created_at": NEW, "user": {"login": "x", "type": "User"}}
    return FakeGitHub(pulls=[pr(8, title="docs: tidy")], closed=merged, issues=[issue]), entries


def test_morning_digest_rolls_up_the_night_once():
    gh, entries = busy_night()
    c = clerk(gh, st=state(entries=entries, ledger_issue=42), jobs=DIGEST)
    c.run()
    c.run()
    [(method, path, data)] = gh.writes
    assert (method, path) == ("POST", "/repos/connabyss/bite/issues/42/comments")
    body = data["body"]
    assert body.startswith("**The Night Ledger** · Fri Jan 15")
    assert "filed 3 entries" in body
    assert "**Merged**\n- #7 fix: empty lists<br>It adds a check for empty lists." in body
    assert "#5" not in body  # merged before the night started
    assert "**Opened**\n- #8 docs: tidy" in body
    assert "**New issues**\n- #9 crash @​someone" in body
    assert "**Lessons from the night**\n- #7: Check the empty case" in body


def test_digest_waits_for_the_morning_hour():
    gh, entries = busy_night()
    clerk(gh, st=state(entries=entries, ledger_issue=42), jobs=DIGEST, digest_hour=9).run()
    assert gh.writes == []


def test_quiet_night_posts_nothing_but_counts_as_done():
    gh = FakeGitHub()
    c = clerk(gh, st=state(ledger_issue=42), jobs=DIGEST)
    c.run()
    assert gh.writes == [] and c.state["last_digest_day"] == "2027-01-15"


def test_first_digest_opens_the_ledger_issue_once():
    gh, entries = busy_night()
    c = clerk(gh, st=state(entries=entries), jobs=DIGEST)
    c.run()
    assert gh.writes[0][:2] == ("POST", "/repos/connabyss/bite/issues")
    assert gh.writes[0][2]["title"] == "The Night Ledger"
    assert gh.writes[1][1] == "/repos/connabyss/bite/issues/300/comments"
    assert c.state["ledger_issue"] == 300


def test_the_ledger_issue_never_gets_a_label():
    gh = FakeGitHub(issues=[{"number": 42, "title": "The Night Ledger", "labels": [], "created_at": NEW,
                             "user": {"login": "connabyss", "type": "User"}}])
    clerk(gh, FakeBrain(local={"labels": ["bug"]}), st=state(ledger_issue=42),
          jobs={"explain": False, "label": True, "digest": False}).run()
    assert gh.writes == []


# ------------------------------------------------------------ labels

def issue(number=9, login="stranger", created=NEW, labels=(), pull=False):
    it = {"number": number, "title": "crash on empty repo", "body": "Traceback ...", "labels": list(labels),
          "user": {"login": login, "type": "User"}, "created_at": created}
    if pull:
        it["pull_request"] = {}
    return it


def test_label_only_from_the_allowed_list():
    gh = FakeGitHub(issues=[issue()])
    c = clerk(gh, FakeBrain(local={"labels": ["bug", "wontfix", "made-up"]}))
    c.run()
    assert gh.writes == [("POST", "/repos/connabyss/bite/issues/9/labels", {"labels": ["bug"]})]
    assert c.state["labeled"] == ["connabyss/bite#9"]


def test_labeled_issues_old_issues_and_prs_are_left_alone():
    gh = FakeGitHub(issues=[issue(1, labels=[{"name": "bug"}]), issue(2, created=OLD), issue(3, pull=True)])
    clerk(gh, FakeBrain(local={"labels": ["bug"]}), jobs={"explain": False, "label": True, "digest": False}).run()
    assert gh.writes == []


# ------------------------------------------------------------ settings and state

def test_config_merges_jobs(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"app_id": "1", "jobs": {"label": False}}), encoding="utf-8")
    cfg = nc.load_config(p)
    assert cfg["app_id"] == "1" and cfg["jobs"] == {"explain": True, "digest": True, "label": False}
    assert cfg["dry_run"] is True  # safe until CH turns it on


def test_dry_run_posts_nothing():
    gh = FakeGitHub(pulls=[pr()], files={7: [f("recent.py")]})
    clerk(gh, dry_run=True).run()
    assert gh.writes == []


def test_state_round_trip_and_first_run_starts_now(tmp_path):
    p = tmp_path / "s.json"
    st = nc.load_state(p, NOW)
    assert st["since"] == nc.iso(NOW)
    st["explained"]["x#1"] = "sha"
    nc.save_state(p, st)
    assert nc.load_state(p, NOW + 999)["explained"] == {"x#1": "sha"}


def test_secrets_stay_out_of_git():
    ignored = (Path(__file__).parent.parent / ".gitignore").read_text(encoding="utf-8")
    for name in ("bot/night_clerk.json", "bot/*.pem", "bot/night_clerk_state.json"):
        assert name in ignored


def test_billed_claude_answer_that_fails_to_parse_still_counts(monkeypatch):
    import sys
    import types
    msg = types.SimpleNamespace(usage=types.SimpleNamespace(input_tokens=1000, output_tokens=1000),
                                stop_reason="end_turn",
                                content=[types.SimpleNamespace(type="text", text="no json here")])
    fake = types.SimpleNamespace(Anthropic=lambda: types.SimpleNamespace(
        beta=types.SimpleNamespace(messages=types.SimpleNamespace(create=lambda **k: msg))))
    monkeypatch.setitem(sys.modules, "anthropic", fake)
    answer, cost = nc.Brain({**nc.DEFAULTS}).claude("s", "u")
    assert answer == {} and cost > 0


def test_claude_not_used_when_worst_case_would_pass_the_cap():
    gh = FakeGitHub(pulls=[pr()], files={7: [f("recent.py", "+x" * 20000)]})
    brain = FakeBrain(claude_ready=True)
    clerk(gh, brain, st=state(spend={nc.month(NOW): 2.99})).run()
    assert [k for k, _ in brain.calls] == ["local"]


def test_model_failure_does_not_skip_the_digest():
    class Boom(FakeBrain):
        def local(self, system, user, schema):
            raise ValueError("no JSON in the model's answer")
    gh = FakeGitHub(pulls=[pr()], files={7: [f("recent.py")]})
    c = clerk(gh, Boom(), jobs={"explain": True, "label": False, "digest": True}, digest_hour=0)
    c.run()
    assert c.state["last_digest_day"]


def test_digest_reports_a_pull_request_opened_then_closed_unmerged():
    gh = FakeGitHub(closed=[pr(number=9, created=NEW, merged_at=None, state="closed")])
    c = clerk(gh, jobs={"explain": False, "label": False, "digest": True}, digest_hour=0)
    c.digest("connabyss/bite", force=True)
    assert "#9" in gh.writes[-1][2]["body"]


def test_dry_run_never_pays_for_claude():
    gh = FakeGitHub(pulls=[pr()], files={7: [f("recent.py", "+x" * 20000)]})
    brain = FakeBrain(claude_ready=True)
    c = clerk(gh, brain, dry_run=True)
    c.run()
    assert [k for k, _ in brain.calls] == ["local"] and c.spent() == 0


def test_unusable_claude_answer_falls_back_to_local_and_is_not_paid_for_twice():
    gh = FakeGitHub(pulls=[pr()], files={7: [f("recent.py", "+x" * 20000)]})
    brain = FakeBrain(claude={}, claude_ready=True, cost=0.2)
    c = clerk(gh, brain)
    c.run()
    c.run()
    assert [k for k, _ in brain.calls] == ["claude", "local"]
    assert c.spent() == 0.2 and c.state["explained"]


def test_dry_run_loop_keeps_its_first_start_time(tmp_path, monkeypatch):
    (tmp_path / "night_clerk.json").write_text(json.dumps({"app_id": "1", "dry_run": True}), encoding="utf-8")
    (tmp_path / nc.DEFAULTS["key_file"]).write_text("not a real key", encoding="utf-8")
    monkeypatch.setattr(nc, "HERE", tmp_path)
    monkeypatch.setattr(nc, "install_token", lambda cfg, repo: FakeGitHub())
    clock = iter(range(NOW, NOW + 10_000, 600))
    monkeypatch.setattr(nc.time, "time", lambda: next(clock))
    seen = []
    monkeypatch.setattr(nc.Clerk, "run", lambda self: seen.append(self.state["since"]))

    def sleep(_):
        if len(seen) >= 3:
            raise StopIteration
    monkeypatch.setattr(nc.time, "sleep", sleep)
    with pytest.raises(StopIteration):
        nc.main(["--config", str(tmp_path / "night_clerk.json")])
    assert len(seen) == 3 and len(set(seen)) == 1


def test_refused_post_reuses_the_paid_note_next_pass():
    class Refuses(FakeGitHub):
        refused = False

        def post(self, path, data):
            if not self.refused:
                self.refused = True
                raise OSError("HTTP Error 403: Forbidden")
            return super().post(path, data)
    gh = Refuses(pulls=[pr()], files={7: [f("recent.py", "+x" * 20000)]})
    brain = FakeBrain(claude_ready=True, cost=0.1)
    c = clerk(gh, brain)
    c.run()
    c.run()
    assert [k for k, _ in brain.calls] == ["claude"] and c.spent() == 0.1
    assert len(gh.writes) == 1 and c.state["explained"] and not c.state["drafts"]


def test_token_can_comment_on_pull_requests():
    import inspect
    assert '"pull_requests": "write"' in inspect.getsource(nc.install_token)


def test_unusable_claude_answer_is_not_paid_for_again_while_lm_studio_sleeps():
    gh = FakeGitHub(pulls=[pr()], files={7: [f("recent.py", "+x" * 20000)]})
    brain = FakeBrain(claude={}, claude_ready=True, up=False, cost=0.2)
    c = clerk(gh, brain)
    c.run()
    c.run()
    brain.up = True
    c.run()
    assert [k for k, _ in brain.calls] == ["claude", "local"] and c.spent() == 0.2
    assert c.state["explained"] and not c.state["claude_failed"]


def test_signing_in_opens_no_console_window(monkeypatch):
    import subprocess
    seen = {}

    def run(cmd, **kw):
        seen.update(kw)
        return subprocess.CompletedProcess(cmd, 0, stdout=b"sig")
    monkeypatch.setattr(nc.subprocess, "run", run)
    monkeypatch.setattr(nc, "find_openssl", lambda: "openssl")
    nc.app_jwt("1", Path("key.pem"), now=NOW)
    assert seen.get("creationflags") == getattr(subprocess, "CREATE_NO_WINDOW", 0) and "creationflags" in seen
