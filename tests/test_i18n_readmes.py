"""The translated READMEs stay linked and in step with the English one.

Every translation is linked from README.md, each one links English and all the others, and every code block in a
translation is, whole, one of the English README's code blocks (so a changed command there fails here until the
translations are updated too).
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
I18N = ROOT / "docs" / "i18n"
LINK = re.compile(r"\]\(([^)\s]+)\)")
OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
REPO_URL = "https://github.com/connabyss/bite/blob/main/"


def blocks(text):
    """The fenced code blocks of a Markdown text, by the CommonMark rule: a block opened by N backticks (or tildes)
    closes on a line of at least N of the same marker and nothing else. A block left open, or an indented opening
    fence (whose body CommonMark would dedent), is an error."""
    found, body, fence = [], None, None
    for line in text.splitlines():
        if fence is None:
            m = OPEN.match(line)
            if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):  # ```x``` on one line is inline code
                if line[0] == " ":  # CommonMark would dedent its body, which this check doesn't do
                    raise ValueError("an indented code fence: start it at the left edge")
                fence, body = m.group(1), []
        elif re.fullmatch(r" {0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}[ \t]*", line):
            found.append("\n".join(body))
            fence = None
        else:
            body.append(line)
    if fence is not None:
        raise ValueError("a code block is never closed")
    return found


def stale_blocks(translation, english):
    """The code blocks of a translation that are not, whole, one of the English README's code blocks."""
    known = set(blocks(english))
    return [b for b in blocks(translation) if b not in known]


def _codes():
    return sorted(p.name[len("README."):-len(".md")] for p in I18N.glob("README.*.md"))


def test_blocks_follow_the_fence_rules():
    assert blocks("```\ngood\n```~\nbad\n```\n") == ["good\n```~\nbad"]
    assert blocks("``````\ngood\n``````\n") == ["good"]
    assert blocks("~~~\na\n~~~~\n```\nb\n```\n") == ["a", "b"]
    assert blocks("````\nx\n```\ny\n````\n") == ["x\n```\ny"]
    assert blocks("```pip install x```\n") == []
    assert blocks("~~~ `info`\na\n~~~\n") == ["a"]
    assert blocks("```\n    run\n```\n") != blocks("```\nrun\n```\n")
    with pytest.raises(ValueError):
        blocks("```\nnever closed\n")
    with pytest.raises(ValueError):
        blocks("  ```\n  run\n  ```\n")


def test_a_shortened_or_changed_block_is_stale():
    english = "```\npip install x\nrun x --free\n```\n"
    assert stale_blocks("```\npip install x\nrun x --free\n```\n", english) == []
    assert stale_blocks("```\npip install x\n```\n", english) == ["pip install x"]
    assert stale_blocks("~~~\npip install x\nrun x --invalid\n~~~\n", english) == ["pip install x\nrun x --invalid"]


def local_path(link):
    """A link into this repository as a path from its root; links elsewhere come back unchanged."""
    return link[len(REPO_URL):] if link.startswith(REPO_URL) else link


def test_local_path_only_unwraps_this_repository():
    assert local_path(REPO_URL + "docs/i18n/README.es.md") == "docs/i18n/README.es.md"
    other = "https://github.com/connabyss/other-repo/blob/main/docs/i18n/README.es.md"
    assert local_path(other) == other


def test_english_readme_links_every_translation():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    linked = {local_path(d) for d in LINK.findall(readme) if "i18n" in d}
    assert sorted(linked) == [f"docs/i18n/README.{c}.md" for c in _codes()]


def test_each_translation_links_english_and_all_others():
    codes = _codes()
    assert len(codes) >= 6
    for code in codes:
        switcher = (I18N / f"README.{code}.md").read_text(encoding="utf-8").splitlines()[2]
        want = ["../../README.md"] + [f"README.{c}.md" for c in codes if c != code]
        assert sorted(LINK.findall(switcher)) == sorted(want), code


def test_translated_code_blocks_match_the_english_readme():
    english = (ROOT / "README.md").read_text(encoding="utf-8")
    for code in _codes():
        stale = stale_blocks((I18N / f"README.{code}.md").read_text(encoding="utf-8"), english)
        assert not stale, f"README.{code}.md has code blocks the English README doesn't: {stale}"
