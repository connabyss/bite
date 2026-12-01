"""The translated READMEs stay linked and in step with the English one.

Every translation is linked from README.md, each one links English and all the others, and every code block in a
translation appears word for word in the English README (so a changed command there fails here until the
translations are updated too).
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
I18N = ROOT / "docs" / "i18n"
FENCE = re.compile(r"```[^\n]*\n(.*?)```", re.S)


def _codes():
    return sorted(p.name[len("README."):-len(".md")] for p in I18N.glob("README.*.md"))


def test_english_readme_links_every_translation():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    linked = sorted(set(re.findall(r"docs/i18n/README\.([\w-]+)\.md", readme)))
    assert linked == _codes()


def test_each_translation_links_english_and_all_others():
    codes = _codes()
    assert len(codes) >= 6
    for code in codes:
        switcher = (I18N / f"README.{code}.md").read_text(encoding="utf-8").splitlines()[2]
        assert "[English](../../README.md)" in switcher, code
        others = sorted(re.findall(r"README\.([\w-]+)\.md", switcher))
        assert others == sorted(c for c in codes if c != code), code


def test_translated_code_blocks_match_the_english_readme():
    english = (ROOT / "README.md").read_text(encoding="utf-8")
    for code in _codes():
        text = (I18N / f"README.{code}.md").read_text(encoding="utf-8")
        for block in FENCE.findall(text):
            assert block.strip() in english, f"README.{code}.md has a code block the English README no longer has:\n{block}"
