"""bite live: the check a coding AI gets the moment it says "fixed" (Claude Code's Stop hook and /bite).
No key, no network: a tiny repo, and the hook's JSON written by hand the way Claude Code sends it."""

import io
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

KIT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT))
import live  # noqa: E402

PY = sys.executable
CODE = "def total(prices, discount=0):\n    return sum(prices) - discount\n"
FIXED = "def total(prices, discount=0):\n    return sum(prices) * (1 - discount / 100)\n"
TEST = "from cart import total\n\n\ndef test_plain():\n    assert total([10, 20]) == 30\n"
# 100 - 10 and 100 * 0.9 are both 90: this test passes with or without the fix (Claude wrote it in a real trial).
WEAK = TEST + "\n\ndef test_discount():\n    assert total([50, 50], 10) == 90\n"
GOOD = TEST + "\n\ndef test_discount():\n    assert total([200], 10) == 180\n"


def git(root, *a, **kw):
    subprocess.run(["git", *a], cwd=root, check=True, capture_output=True, **kw)


def make(tmp_path):
    root = tmp_path / "shop"
    root.mkdir()
    git(root, "init", "-q")
    (root / "cart.py").write_text(CODE)
    (root / "test_cart.py").write_text(TEST)
    (root / ".bite.ini").write_text(f"[kit]\ntest_command = {PY} -m pytest -q -p no:cacheprovider\n")
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "start")
    return root


def stop(root, again=False, session="s1", transcript=""):
    return live.hook({"session_id": session, "cwd": str(root), "stop_hook_active": again,
                      "transcript_path": transcript})


def test_no_test_noticed_sends_back_once_then_warns(tmp_path):
    root = make(tmp_path)
    (root / "cart.py").write_text(FIXED)
    first = stop(root)
    assert first.get("decision") == "block" and "cart.py" in first["reason"] and "fails without your change" in first["reason"]
    second = stop(root, again=True)  # Claude stopped again without adding a test
    assert "decision" not in second and "no test noticed" in second["systemMessage"]
    assert stop(root, again=True) == {}  # warned once is enough: no repeat for the same change
    assert stop(root, session="s2").get("decision") == "block"  # a new session gets its one send-back too


def test_a_new_test_that_passes_without_the_fix_is_caught(tmp_path):
    root = make(tmp_path)
    (root / "cart.py").write_text(FIXED)
    (root / "test_cart.py").write_text(WEAK)
    r = live.check(root)
    assert r["status"] == "tests_blind" and r["test_code"] == ["test_cart.py"]
    assert "don't notice" in live.say(r)
    assert "Those tests pass without your change" in stop(root)["reason"]


def test_a_test_that_notices_gets_a_tick(tmp_path):
    root = make(tmp_path)
    (root / "cart.py").write_text(FIXED)
    (root / "test_cart.py").write_text(GOOD)
    out = stop(root)
    assert "decision" not in out and "✅" in out["systemMessage"] and "test_discount" in out["systemMessage"]


def test_a_change_committed_during_the_turn_is_still_checked(tmp_path):
    root = make(tmp_path)
    (root / "cart.py").write_text(FIXED)
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "Fix discount",
        env={**__import__("os").environ, "GIT_COMMITTER_DATE": "2030-01-01T12:00:00Z"})
    tr = tmp_path / "t.jsonl"
    tr.write_text(json.dumps({"type": "user", "timestamp": "2030-01-01T11:59:00Z",
                              "message": {"role": "user", "content": "fix the discount"}}) + "\n"
                  + json.dumps({"type": "user", "timestamp": "2030-01-01T12:00:30Z",  # a tool result: not the person
                                "message": {"content": [{"type": "tool_result", "content": "ok"}]}}) + "\n")
    out = stop(root, transcript=str(tr))
    assert out.get("decision") == "block" and "cart.py" in out["reason"]


def test_nothing_changed_stays_quiet(tmp_path):
    root = make(tmp_path)
    (root / "notes.md").write_text("not code\n")
    assert stop(root) == {}
    assert live.check(root)["status"] == "nothing"


def test_tests_already_failing_are_named_not_called_a_pass(tmp_path):
    root = make(tmp_path)
    (root / "cart.py").write_text("def total(prices, discount=0):\n    return 0\n")
    r = live.check(root)
    assert r["status"] == "cant" and "fail with the change in" in r["why"]


def test_couldnt_check_exits_3_so_a_hook_never_reads_it_as_a_pass(tmp_path, monkeypatch, capsys):
    # robot-room issue 1 (CodeRabbit on bite PR 430): a pre-commit hook showed Passed when Bite couldn't check
    root = make(tmp_path)
    (root / "cart.py").write_text("def total(prices, discount=0):\n    return 0\n")
    monkeypatch.chdir(root)
    assert live.main([]) == live.CANT == 3
    assert "couldn't check" in capsys.readouterr().out


def test_staged_counts_only_what_the_commit_holds(tmp_path, monkeypatch):
    # robot-room issue 2 (CodeRabbit on bite PR 430): an untracked test noticed a staged change, so the hook passed
    # a commit whose own tests don't guard it
    root = make(tmp_path)
    (root / "cart.py").write_text(FIXED)
    git(root, "add", "cart.py")
    (root / "test_new.py").write_text("from cart import total\n\n\ndef test_d():\n    assert total([200], 10) == 180\n")
    assert live.check(root, breaks=False)["status"] == "guarded"  # the working folder: the new test counts
    assert live.staged_check(root, breaks=False)["status"] == "unguarded"  # the commit: it doesn't
    git(root, "add", "test_new.py")
    assert live.staged_check(root, breaks=False)["status"] == "guarded"
    (root / "cart.py").write_text(CODE)  # an unstaged edit that undoes the fix: the commit still holds the fix
    assert live.staged_check(root, breaks=False)["status"] == "guarded"
    monkeypatch.chdir(root)
    assert live.main(["--staged", "--no-mutate"]) == 0
    assert not list((tmp_path).glob("bite_staged_*")) and "bite_staged" not in subprocess.run(
        ["git", "worktree", "list"], cwd=root, capture_output=True, text=True).stdout  # the throwaway copy is gone


def test_staged_ignores_a_working_tree_that_lies_three_ways(tmp_path):
    # CodeRabbit on PR 451, twice: staged mode still read the working tree. An untracked Cargo.toml (a cargo guess),
    # an unstaged .bite.ini that hides the code, and a folder where the staged file is: the commit is still checked
    root = make(tmp_path)
    (root / ".bite.ini").unlink()
    git(root, "rm", "-q", "--cached", ".bite.ini")
    (root / "cart.py").write_text(FIXED)
    (root / "test_cart.py").write_text(GOOD)
    git(root, "add", "-A")
    (root / "Cargo.toml").write_text('[package]\nname = "x"\nversion = "0.1.0"\n')
    (root / ".bite.ini").write_text("[bite]\ntest_command = cargo test\ntest_covers = nothing/*\n")
    (root / "cart.py").unlink()
    (root / "cart.py").mkdir()
    r = live.staged_check(root, breaks=False)
    assert r["status"] == "guarded" and "pytest" in r["cmd"] and r["code"] == ["cart.py"]


def test_staged_keeps_your_own_box_even_if_the_commit_drops_it(tmp_path, monkeypatch):
    # CodeRabbit on PR 451 (security): tests meant to run in a box must not run on the host because a staged
    # .bite.ini left contain_command out
    root = make(tmp_path)
    ini = (root / ".bite.ini").read_text()
    (root / "cart.py").write_text(FIXED)
    git(root, "add", "cart.py")
    (root / ".bite.ini").write_text(ini + "contain_command = docker run --rm box sh -c {cmd}\n")  # local, unstaged
    seen = []
    monkeypatch.setattr(live, "check", lambda root, base="HEAD", breaks=True, log=None, box=None: seen.append(box) or
                        {"status": "nothing"})
    live.staged_check(root, breaks=False)
    assert seen == [{"contain": "docker run --rm box sh -c {cmd}", "box": ""}]


def test_staged_puts_lfs_files_back(tmp_path):
    # CodeRabbit on PR 451: a staged Git LFS fixture came out as a pointer, so a good commit got "couldn't check"
    import hashlib
    root = make(tmp_path)
    data = b"200\n"
    oid = hashlib.sha256(data).hexdigest()
    store = root / ".git" / "lfs" / "objects" / oid[:2] / oid[2:4]
    store.mkdir(parents=True)
    (store / oid).write_bytes(data)
    (root / "price.txt").write_bytes(f"version https://git-lfs.github.com/spec/v1\noid sha256:{oid}\nsize 4\n".encode())
    (root / "cart.py").write_text(FIXED)
    (root / "test_cart.py").write_text(TEST + "\n\ndef test_discount():\n    p = int(open('price.txt').read())\n"
                                        "    assert total([p], 10) == 180\n")
    git(root, "add", "-A")
    assert live.staged_check(root, breaks=False)["status"] == "guarded"


def test_the_hook_never_breaks_the_session(tmp_path, capsys):
    with patch("sys.stdin", io.StringIO("not json")):
        assert live.main(["--hook"]) == 0
    out = capsys.readouterr().out
    assert json.loads(out)["systemMessage"].startswith("Bite's live check stopped")


def test_bite_live_prints_the_result_for_slash_bite(tmp_path, monkeypatch, capsys):
    root = make(tmp_path)
    (root / "cart.py").write_text(FIXED)
    monkeypatch.chdir(root)
    import recent
    assert recent.main(["live"]) == 1
    assert "no test noticed the change to cart.py" in capsys.readouterr().out


def test_a_repository_with_no_commits_says_so_instead_of_naming_head(tmp_path, monkeypatch, capsys):
    root = tmp_path / "empty"
    root.mkdir()
    git(root, "init", "-q")
    (root / "cart.py").write_text(CODE)
    monkeypatch.chdir(root)
    import recent
    assert recent.main(["live"]) == 0
    out = capsys.readouterr().out
    assert "this repository has no commits yet" in out
    assert "Make a first commit, then run bite live again." in out
    assert "--since HEAD" not in out


def test_a_missing_since_ref_still_names_the_ref(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(make(tmp_path))
    import recent
    assert recent.main(["live", "--since", "nosuchbranch"]) == 1
    assert "--since nosuchbranch isn't a commit or branch in this repository." in capsys.readouterr().out


def test_the_plugin_runs_these_commands():
    hooks = json.loads((KIT / "plugin-live" / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    hook = hooks["hooks"]["Stop"][0]["hooks"][0]
    assert hook["command"] == "node" and hook["args"] == ["${CLAUDE_PLUGIN_ROOT}/hooks/stop.js"]
    assert '"live", "--hook"' in (KIT / "plugin-live" / "hooks" / "stop.js").read_text(encoding="utf-8")
    assert "`bite live`" in (KIT / "plugin" / "commands" / "bite.md").read_text(encoding="utf-8")
    market = json.loads((KIT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    for entry in market["plugins"]:
        manifest = json.loads((KIT / entry["source"] / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        assert manifest["name"] == entry["name"]
    assert market["renames"]["bite"] == "bite-check"  # old installs (bite@bite) keep the automatic check


def test_the_directory_plugin_runs_no_commands_of_its_own():
    # Claude's plugin directory holds hooks, inline shell and scripts from organizations that aren't Verified,
    # so the plugin submitted there (plugin/) has only the skill and a command that asks Claude to run Bite
    folder = KIT / "plugin"
    assert not (folder / "hooks").exists()
    assert not [p for p in folder.rglob("*") if p.suffix in (".js", ".sh", ".py", ".ps1")]
    command = (folder / "commands" / "bite.md").read_text(encoding="utf-8")
    assert "!`" not in command and "allowed-tools" not in command


def test_unknown_live_option_errors_and_points_to_help(capsys):
    assert live.main(["--bogus"]) == 2
    out = capsys.readouterr().out
    assert out == "Bite: unknown option '--bogus'. Run bite live --help for the options.\n"


def test_unknown_option_after_a_valid_option_also_errors(capsys):
    assert live.main(["--since", "HEAD", "--bogus"]) == 2
    assert capsys.readouterr().out == "Bite: unknown option '--bogus'. Run bite live --help for the options.\n"


def test_typo_of_since_option_errors_with_exit_code_2(capsys):
    # The issue's example: --sinse is a typo, not an option.
    assert live.main(["--sinse", "main"]) == 2
    assert capsys.readouterr().out == "Bite: unknown option '--sinse'. Run bite live --help for the options.\n"


def test_since_with_nothing_after_it_errors_with_exit_code_2(capsys):
    assert live.main(["--since"]) == 2
    assert capsys.readouterr().out == "Bite: --since needs a commit or branch after it, like bite live --since main.\n"


def test_no_tests_found_with_the_change_out_is_not_a_catch(tmp_path):
    # CodeRabbit on PR 436: if taking the change out leaves the runner finding no tests at all ("Ran 0 tests",
    # "NO TESTS RAN"), that run failed, but no test noticed anything, so it isn't a ✅.
    root = make(tmp_path)
    (root / "runner.py").write_text(
        "import sys\nfrom pathlib import Path\n"
        "if 'discount / 100' in Path('cart.py').read_text():\n"
        "    print('Ran 1 test in 0.001s'); print('OK')\n"
        "else:\n"
        "    print('Ran 0 tests in 0.000s'); print('NO TESTS RAN'); sys.exit(5)\n")
    (root / ".bite.ini").write_text(f"[kit]\ntest_command = {PY} runner.py\n")
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "runner")
    (root / "cart.py").write_text(FIXED)
    r = live.check(root)
    assert r["status"] == "cant" and "no tests ran" in r["why"], r


def test_answers_cached_before_the_no_tests_ran_fix_are_not_reused(tmp_path):
    # A Stop hook may have cached "guarded" for a run where no tests were found with the change out. The policy
    # part of the cache key moved past "2", so those old answers are checked again instead of reused.
    assert live.policy(make(tmp_path)).split(":")[0] not in ("", "1", "2")


def test_a_setup_that_fails_with_the_change_out_still_counts_as_noticed(tmp_path):
    # unittest's setUpClass failing runs no test methods ("Ran 0 tests") but reports FAILED (errors=1): that
    # failure came from taking the change out, so it's a catch, not "no tests ran".
    root = make(tmp_path)
    (root / "runner.py").write_text(
        "import sys\nfrom pathlib import Path\n"
        "if 'discount / 100' in Path('cart.py').read_text():\n"
        "    print('Ran 1 test in 0.001s'); print('OK')\n"
        "else:\n"
        "    print('ERROR: setUpClass (test_cart.T)'); print('Ran 0 tests in 0.000s'); print('FAILED (errors=1)')\n"
        "    sys.exit(1)\n")
    (root / ".bite.ini").write_text(f"[kit]\ntest_command = {PY} runner.py\n")
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "runner")
    (root / "cart.py").write_text(FIXED)
    assert live.check(root)["status"] in ("guarded", "survivors"), "a test noticed: not \"cant\""


def test_pytest_finding_no_tests_with_the_change_out_is_not_a_catch(tmp_path):
    # CodeRabbit on PR 436: pytest's own empty run says "no tests ran in 0.00s" and exits 5, with no count.
    root = make(tmp_path)
    (root / "runner.py").write_text(
        "import sys\nfrom pathlib import Path\n"
        "if 'discount / 100' in Path('cart.py').read_text():\n"
        "    print('1 passed in 0.01s')\n"
        "else:\n"
        "    print('no tests ran in 0.00s'); sys.exit(5)\n")
    (root / ".bite.ini").write_text(f"[kit]\ntest_command = {PY} runner.py\n")
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "runner")
    (root / "cart.py").write_text(FIXED)
    r = live.check(root)
    assert r["status"] == "cant" and "no tests ran" in r["why"], r


def test_pytest_empty_run_with_a_warning_with_the_change_out_is_not_a_catch(tmp_path):
    # CodeRabbit on PR 436: an empty pytest run that also warns sums up as "1 warning in 0.01s", not
    # "no tests ran", and still exits 5 (no tests collected). That exit alone means no test ran.
    root = make(tmp_path)
    (root / "pytest.py").write_text(  # stands in for pytest: `python -m pytest` finds it first in the project
        "import sys\nfrom pathlib import Path\n"
        "if 'discount / 100' in Path('cart.py').read_text():\n"
        "    print('1 passed in 0.01s')\n"
        "else:\n"
        "    print('1 warning in 0.01s'); sys.exit(5)\n")
    (root / ".bite.ini").write_text(f"[kit]\ntest_command = {PY} -m pytest\n")
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "runner")
    (root / "cart.py").write_text(FIXED)
    r = live.check(root)
    assert r["status"] == "cant" and "no tests ran" in r["why"], r


def test_a_wrapper_named_like_pytest_that_exits_5_still_counts_as_noticed(tmp_path):
    # CodeRabbit on PR 436: only pytest itself promises that exit 5 means "no tests collected". A wrapper
    # script that merely has pytest in its name and exits 5 on a failed test still noticed the change.
    root = make(tmp_path)
    (root / "run_pytest_suite.py").write_text(
        "import sys\nfrom pathlib import Path\n"
        "if 'discount / 100' in Path('cart.py').read_text():\n"
        "    print('1 passed in 0.01s')\n"
        "else:\n"
        "    print('the totals are wrong'); sys.exit(5)\n")
    (root / ".bite.ini").write_text(f"[kit]\ntest_command = {PY} run_pytest_suite.py\n")
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "runner")
    (root / "cart.py").write_text(FIXED)
    r = live.check(root, breaks=False)
    assert r["status"] == "guarded", r


def maven_project(tmp_path):
    root = make(tmp_path)
    (root / ".bite.ini").write_text("[kit]\ntest_command = mvn -q test\n")
    java = root / "src" / "main" / "java" / "Cart.java"
    java.parent.mkdir(parents=True)
    java.write_text("class Cart { int total(int p) { return p; } }\n")
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "maven")
    java.write_text("class Cart { int total(int p) { return Math.max(0, p); } }\n")
    return root


def check_with_runs(root, second):
    calls = []

    def run(cfg, folder):
        calls.append(1)
        if len(calls) == 1:
            return {"ok": True, "why": "", "fails": [], "count": None, "secs": 1, "rc": 0,
                    "out": "Tests run: 1, Failures: 0, Errors: 0, Skipped: 0\n"}
        return second
    with patch.object(live.bite, "run_tests", run), patch.object(live.recent, "preflight", lambda cfg: ""):
        return live.check(root, breaks=False)


def test_a_build_that_breaks_with_the_change_out_still_counts_as_noticed(tmp_path):
    # CodeRabbit on PR 436: Maven printing no "Tests run:" is no proof that no test ran. With the change taken
    # out the build broke, which is the tests noticing, as before the no-tests-ran fix.
    r = check_with_runs(maven_project(tmp_path), {"ok": False, "why": "exit 1", "fails": [], "count": None,
                                                   "out": "[INFO] BUILD FAILURE\n", "secs": 2, "rc": 1})
    assert r["status"] == "guarded", r


def test_a_run_that_times_out_with_the_change_out_is_not_called_empty(tmp_path):
    # CodeRabbit on PR 436: a run cut off by the time limit may never print its summary, so an output that looks
    # empty says nothing about whether tests ran. It keeps the old hang verdict: noticed.
    r = check_with_runs(maven_project(tmp_path), {"ok": False, "why": "timed out after 60s", "fails": [],
                                                   "count": None, "out": "No tests found for given includes\n",
                                                   "hung": True, "secs": 60})
    assert r["status"] == "guarded", r


def test_a_cached_answer_is_not_reused_after_the_test_command_changes(tmp_path):
    # the guessed runner can switch (pytest installed later): the cache key carries the command
    root = make(tmp_path)
    before = live.policy(root)
    (root / ".bite.ini").write_text(f"[kit]\ntest_command = {PY} -m unittest\n")
    assert live.policy(root) != before


def test_every_test_skipped_with_the_change_out_still_sends_it_back(tmp_path):
    # a passing run with every test skipped never noticed the change: it stays "no test noticed" (send-back,
    # exit 1), as before the no-tests-ran fix, not "couldn't check"
    root = make(tmp_path)
    (root / "runner.py").write_text(
        "from pathlib import Path\n"
        "if 'discount / 100' in Path('cart.py').read_text():\n"
        "    print('1 passed in 0.01s')\n"
        "else:\n"
        "    print('3 skipped in 0.01s')\n")
    (root / ".bite.ini").write_text(f"[kit]\ntest_command = {PY} runner.py\n")
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "runner")
    (root / "cart.py").write_text(FIXED)
    assert live.check(root)["status"] == "unguarded"


def test_an_answer_is_saved_under_the_command_the_check_really_ran(tmp_path, monkeypatch):
    # CodeRabbit on PR 436: the check read the settings, then read them again for the cache key. If pytest got
    # installed in between, a unittest answer was saved under the pytest key and reused later.
    root = make(tmp_path)
    (root / "cart.py").write_text(FIXED)
    real, calls = live.repo.load_cfg, []

    def load(folder, *a, **k):
        cfg = real(folder, *a, **k)
        calls.append(1)
        if len(calls) > 1:  # every read after the first guesses another runner
            cfg.test_cmd = cfg.test_cmd + " --other-runner"
        return cfg
    monkeypatch.setattr(live.repo, "load_cfg", load)
    r = live.check(root, breaks=False)
    ran = live.policy(root, real(root))  # the settings the check ran with: its first read
    assert r["key"] == live.fingerprint(root, "HEAD", live.changed(root, "HEAD"), ran) + "-", r


def test_a_small_break_that_hides_every_test_is_not_a_catch(tmp_path):
    # CodeRabbit on PR 436: a break that makes unittest find no test ("Ran 0 tests", NO TESTS RAN, exit 5) said
    # nothing about the tests, but the small-breaks loop only looked for an empty run when the run passed
    root = make(tmp_path)
    (root / "runner.py").write_text(
        "import sys\nfrom pathlib import Path\n"
        "text = Path('cart.py').read_text()\n"
        f"if text == {FIXED!r}:\n"
        "    print('Ran 1 test in 0.001s'); print(); print('OK')\n"
        f"elif text == {CODE!r}:\n"
        "    print('FAIL: test_discount'); print('Ran 1 test in 0.001s'); print(); print('FAILED (failures=1)'); sys.exit(1)\n"
        "else:\n"
        "    print('Ran 0 tests in 0.000s'); print(); print('NO TESTS RAN'); sys.exit(5)\n")
    (root / ".bite.ini").write_text(f"[kit]\ntest_command = {PY} runner.py\n")
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "runner")
    (root / "cart.py").write_text(FIXED)
    r = live.check(root)
    m = r.get("mutants") or {}
    assert m.get("tried", 0) == 0 and m.get("caught", 0) == 0 and m.get("broken", 0) > 0, r
