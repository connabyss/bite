"""Offline checks for the Findability check (.github/findability.py): no browser, no network. Runs under pytest
or on its own (python3 tests/<this file>). The browser part only measures boxes; the judging is here."""
import importlib.util
import json
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("findability", ROOT / ".github" / "findability.py")
findability = importlib.util.module_from_spec(spec)
spec.loader.exec_module(findability)
place = findability.placement


def box(x, y, w, h):
    return {"x": x, "y": y, "width": w, "height": h}


def test_a_payoff_wholly_on_the_first_screen_passes():
    assert place("hero", box(260, 120, 760, 360), 20, 1280, 800) is None


def test_a_payoff_below_the_first_screen_fails_and_says_by_how_much():
    assert place("hero", box(260, 600, 760, 360), 20, 1280, 800) == \
        "~ the payoff 'hero' ends 140px below the README's first screen (800px)"


def test_a_payoff_off_the_side_fails_even_when_its_bottom_fits():
    assert "runs off the side" in place("hero", box(1400, 100, 300, 327), 0, 1280, 800)
    assert "runs off the side" in place("hero", box(-40, 100, 300, 327), 0, 1280, 800)


def test_a_picture_that_did_not_load_fails_even_with_a_box():
    assert place("hero.svg", box(260, 120, 760, 360), 20, 1280, 800, loaded=False) == \
        "~ the picture 'hero.svg' is in the README but didn't load"


def test_a_hidden_payoff_fails():
    assert "not shown" in place("hero", box(0, 0, 0, 0), 0, 1280, 800)
    assert "not shown" in place("hero", None, 0, 1280, 800)


def test_findability_refuses_a_payoff_that_is_both_or_neither():
    for bad in ([{"text": "a", "image": "b.svg"}], [{}], []):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / "f.json"
            cfg.write_text(json.dumps({"repo": "x/y", "payoffs": bad}), encoding="utf-8")
            try:
                findability.load_config(cfg)
            except ValueError:
                continue
            raise AssertionError(f"accepted {bad}")


def test_every_payoff_is_in_the_readme_before_any_badge():
    _, width, height, payoffs = findability.load_config()
    assert (width, height) == (1280, 800)
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    first_badge = readme.index("[![")
    for p in payoffs:
        what = p.get("text") or p["image"]
        assert what in readme, f"{what!r} isn't in README.md"
        assert readme.index(what) < first_badge, f"{what!r} comes after the first badge"


if __name__ == "__main__":
    tests = [f for name, f in sorted(globals().items()) if name.startswith("test_")]
    for t in tests:
        t()
    print(f"ok: {len(tests)} findability checks")
