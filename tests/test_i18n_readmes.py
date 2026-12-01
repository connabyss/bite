"""The translated READMEs stay linked and in step with the English one.

Every translation is linked from README.md, each one links English and all the others, and every code block in a
translation is, whole, one of the English README's code blocks (so a changed command there fails here until the
translations are updated too).
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
I18N = ROOT / "docs" / "i18n"
# A fenced block: ``` or ~~~ (3 or more), closed by the same marker at least as long, with only trailing spaces.
FENCE = re.compile(r"^(`{3,}|~{3,})[^\n]*\n(.*?)^\1[`~]*[ \t]*$", re.S | re.M)
LINK = re.compile(r"\]\(([^)\s]+)\)")


def _codes():
    return sorted(p.name[len("README."):-len(".md")] for p in I18N.glob("README.*.md"))


def _blocks(text):
    return [m.group(2).strip() for m in FENCE.finditer(text)]


def test_english_readme_links_every_translation():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    linked = sorted({d for d in LINK.findall(readme) if "/i18n/" in d})
    assert [d.rsplit("/", 1)[1] for d in linked] == [f"README.{c}.md" for c in _codes()]
    for d in linked:
        assert d.endswith(f"docs/i18n/{d.rsplit('/', 1)[1]}"), d


def test_each_translation_links_english_and_all_others():
    codes = _codes()
    assert len(codes) >= 6
    for code in codes:
        switcher = (I18N / f"README.{code}.md").read_text(encoding="utf-8").splitlines()[2]
        want = ["../../README.md"] + [f"README.{c}.md" for c in codes if c != code]
        assert sorted(LINK.findall(switcher)) == sorted(want), code


def test_translated_code_blocks_match_the_english_readme():
    english = set(_blocks((ROOT / "README.md").read_text(encoding="utf-8")))
    for code in _codes():
        text = (I18N / f"README.{code}.md").read_text(encoding="utf-8")
        blocks = _blocks(text)
        assert len(blocks) == text.count("```") // 2 + text.count("~~~") // 2, code
        for block in blocks:
            assert block in english, f"README.{code}.md has a code block the English README doesn't:\n{block}"
