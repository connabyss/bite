"""The weekly Findability check (.github/findability.py) looks for these on the README's first screen."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("findability", ROOT / ".github" / "findability.py")
findability = importlib.util.module_from_spec(spec)
spec.loader.exec_module(findability)


def test_findability_checks_this_repo_and_its_payoffs_are_in_the_readme():
    repo, width, height, payoffs = findability.load_config()
    assert repo == "connabyss/bite"
    assert (width, height) == (1280, 800)
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for p in payoffs:
        assert (p.get("text") or p["image"]) in readme


def test_readme_leads_with_the_payoff_before_any_badge():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert readme.index("bite-catch.svg") < readme.index("[![")
    assert "Read this in:" not in readme.split("bite-catch.svg")[0]


def test_findability_refuses_a_payoff_that_is_both_or_neither(tmp_path):
    for bad in ([{"text": "a", "image": "b.svg"}], [{}], []):
        cfg = tmp_path / "f.json"
        cfg.write_text(json.dumps({"repo": "x/y", "payoffs": bad}), encoding="utf-8")
        with pytest.raises(ValueError):
            findability.load_config(cfg)
