"""A commit title that names someone ("thanks @alice", "Bump @types/node") must not notify them when Bite's pull
request comment quotes it (found by the overnight stress test, 2026-11-01), and the job page and FREE_REPORT.md must
not link them either (seen on Bite's own CI job page, 2026-12-02)."""

import os
import subprocess
import sys
from types import SimpleNamespace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import recent  # noqa: E402


def test_a_quoted_title_pings_nobody(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subject = "Fix rounding, thanks @alice (Bump @types/node)"
    cs = [{"sha": "a" * 40, "subject": subject, "undo": "unguarded", "code": ["shop.py"]},
          {"sha": "b" * 40, "subject": "Fix totals", "undo": "undone since", "code": ["x.py"],
           "undone_by": {"sha": "c" * 40, "subject": "Simplify, cc @bob"}}]
    text = recent.write_comment(tmp_path, cs, newest="a" * 40).read_text(encoding="utf-8")
    for name in ("@alice", "@types", "@bob"):
        assert name not in text  # GitHub would notify them
        assert name.replace("@", "@⁠") in text  # still there to read


def test_code_and_addresses_are_left_alone():
    lines = ["Commit “mail me at a@b.org”", "`@pytest.fixture`", "~~~~python", "@pytest.fixture", "def x(): pass",
             "~~~~", "thanks @carol"]
    out = recent.no_pings(lines)
    assert out[:6] == lines[:6] and out[6] == "thanks @⁠carol"


def test_a_backtick_with_no_partner_does_not_hide_a_mention():
    # GitHub reads a lone backtick as plain text, so "@alice" after it would still be a mention
    assert recent.no_pings(["Fix `parser, thanks @alice"]) == ["Fix `parser, thanks @\u2060alice"]
    assert recent.no_pings(["`@a` and `b, cc @bob"]) == ["`@a` and `b, cc @\u2060bob"]


def test_escaped_backticks_are_text_and_double_backtick_spans_are_code():
    assert recent.no_pings(["Fix \\` thanks @alice \\`"]) == ["Fix \\` thanks @\u2060alice \\`"]
    assert recent.no_pings(["Use ``@types/node`` now, cc @bob"]) == ["Use ``@types/node`` now, cc @\u2060bob"]
    assert recent.no_pings(["``a ` @b`` and @c"]) == ["``a ` @b`` and @\u2060c"]
    assert recent.no_pings(["Use \\\\``@types/node`` now"]) == ["Use \\\\``@types/node`` now"]  # \\ escapes itself


def test_the_job_page_table_links_nobody():
    rows = [{"sha": "a" * 40, "subject": "Fix rounding, thanks @alice (Bump @types/node)", "result": "no_test_noticed",
             "label": "❌ NO TEST NOTICED"}]
    table = recent.summary_table(rows)
    assert "@alice" not in table and "@types" not in table
    assert "@\u2060alice" in table and "`aaaaaaaa`" in table
    # a lone backtick in the title must not pair with the test file's backticks in the next cell
    rows[0].update(subject="Fix `parser, thanks @alice", missing_test={"test_file": "tests/test_x.py"})
    table = recent.summary_table(rows)
    assert "@alice" not in table and "`tests/test_x.py`" in table
    rows[0]["subject"] = "``` thanks @alice"  # a table cell holds no fenced block, so this is prose too
    assert "@alice" not in recent.summary_table(rows)


def test_free_report_links_nobody(tmp_path):
    def git(*a):
        subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q")
    (tmp_path / "shop.py").write_text("x = 1\n", encoding="utf-8")
    git("add", ".")
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "start")
    (tmp_path / "shop.py").write_text("x = 2\n", encoding="utf-8")
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "Fix rounding, thanks @alice")
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True).stdout.strip()
    c = {"sha": sha, "subject": "Fix rounding, thanks @alice", "undo": "unguarded", "code": ["shop.py"]}
    cfg = SimpleNamespace(test_cmd="python -m pytest")
    text = recent.write_free(tmp_path, cfg, [c]).read_text(encoding="utf-8")
    assert f"## 1. {sha[:8]} Fix rounding, thanks @\u2060alice" in text
    prose = text.split("```")[::2]  # inside a code block GitHub links nobody, and the note there pastes as it is
    assert not any("@alice" in part for part in prose)


def test_the_suite_never_writes_to_the_real_job_page():
    assert "GITHUB_STEP_SUMMARY" not in os.environ


def test_a_backtick_inside_html_does_not_hide_a_mention():
    # GitHub reads raw HTML before code spans, so the backtick in the comment pairs with nothing
    for title in ["Fix <!-- ` --> thanks @alice `", 'Fix <a title="`">x</a> thanks @alice `',
                  "Fix [x](/a`b) thanks @alice `"]:
        assert "@alice" not in recent.no_pings([title])[0]
        assert "@alice" not in recent.summary_table([{"sha": "b" * 40, "subject": title, "result": "held",
                                                      "label": "✅"}])
    assert recent.no_pings(["Use `@types/node` for 2 < 3"]) == ["Use `@types/node` for 2 < 3"]  # not a tag


def test_a_fence_line_inside_output_does_not_close_the_block():
    # "```text" in a failure can't close a fence (a closer has no info string), so the recipe after stays code
    lines = ["````", "```text", "thanks @alice", "````", "Run `npm test -- @scope/pkg`", "```", "npm test @scope/x",
             "```"]
    out = recent.no_pings(lines)
    assert out[2] == "thanks @alice" and out[6] == "npm test @scope/x"
    assert recent.no_pings(["~~~", "@a", "~~~~", "hi @bob"]) == ["~~~", "@a", "~~~~", "hi @⁠bob"]
