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
OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def blocks(text):
    """The fenced code blocks of a Markdown text, by the CommonMark rule: a block opened by N backticks (or tildes)
    closes on a line of at least N of the same marker and nothing else. A block left open is an error."""
    found, body, fence = [], None, None
    for line in text.splitlines():
        if fence is None:
            m = OPEN.match(line)
            if m:
                fence, body = m.group(1), []
        elif re.fullmatch(r" {0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}[ \t]*", line):
            found.append("\n".join(body).strip())
            fence = None
        else:
            body.append(line)
    if fence is not None:
        raise ValueError("a code block is never closed")
    return found


def _codes():
    return sorted(p.name[len("README."):-len(".md")] for p in I18N.glob("README.*.md"))


def test_blocks_follow_the_fence_rules():
    assert blocks("```\ngood\n```~\nbad\n```\n") == ["good\n```~\nbad"]
    assert blocks("``````\ngood\n``````\n") == ["good"]
    assert blocks("~~~\na\n~~~~\n```\nb\n```\n") == ["a", "b"]
    with pytest.raises(ValueError):
        blocks("```\nnever closed\n")


def test_english_readme_links_every_translation():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    linked = {re.sub(r"^https://github\.com/connabyss/[\w-]+/blob/main/", "", d)
              for d in LINK.findall(readme) if "i18n" in d}
    assert sorted(linked) == [f"docs/i18n/README.{c}.md" for c in _codes()]


def test_each_translation_links_english_and_all_others():
    codes = _codes()
    assert len(codes) >= 6
    for code in codes:
        switcher = (I18N / f"README.{code}.md").read_text(encoding="utf-8").splitlines()[2]
        want = ["../../README.md"] + [f"README.{c}.md" for c in codes if c != code]
        assert sorted(LINK.findall(switcher)) == sorted(want), code


def test_translated_code_blocks_match_the_english_readme():
    english = set(blocks((ROOT / "README.md").read_text(encoding="utf-8")))
    for code in _codes():
        for block in blocks((I18N / f"README.{code}.md").read_text(encoding="utf-8")):
            assert block in english, f"README.{code}.md has a code block the English README doesn't:\n{block}"
