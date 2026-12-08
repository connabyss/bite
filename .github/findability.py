"""Findability check: does a stranger see the payoff on the README's first screen?

Opens the README the way GitHub renders it, in a desktop browser window, and checks that each payoff in
.github/findability.json (a piece of text or a picture) sits wholly inside the first screen of the README.
It saves what it saw to findability.png either way. Plain Python + Playwright, no AI.

    python .github/findability.py                     # the README on github.com, default branch
    python .github/findability.py --ref <sha>         # the README at a commit (pull requests)
    python .github/findability.py --file page.html    # a saved page, for the tests
"""
import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "findability.json"


def load_config(path=CONFIG):
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    width, height = cfg.get("screen", [1280, 800])
    payoffs = cfg["payoffs"]
    if not payoffs or not all(("text" in p) != ("image" in p) for p in payoffs):
        raise ValueError("findability.json: each payoff needs exactly one of text or image")
    return cfg["repo"], width, height, payoffs


def locate(readme, payoff):
    """The element on the page for one payoff, or None."""
    if "text" in payoff:
        hit = readme.get_by_text(payoff["text"], exact=False)
    else:
        name = payoff["image"]
        hit = readme.locator(f'img[src*="{name}"], img[data-canonical-src*="{name}"]')
    return hit.first if hit.count() else None


def check(page, height, payoffs):
    """Lines saying what is and isn't on the README's first screen. Empty means every payoff is there."""
    readme = page.locator("article.markdown-body").first
    if not readme.count():
        return ["~ no README on the page (GitHub may have changed its layout)"]
    readme.scroll_into_view_if_needed()
    page.evaluate("(el) => el.scrollIntoView({block: 'start'})", readme.element_handle())
    page.wait_for_timeout(500)
    top = readme.bounding_box()["y"]
    problems = []
    for payoff in payoffs:
        what = payoff.get("text") or payoff.get("image")
        el = locate(readme, payoff)
        if el is None:
            problems.append(f"~ the payoff {what!r} isn't in the README at all")
            continue
        box = el.bounding_box()
        if box is None or box["height"] == 0:
            problems.append(f"~ the payoff {what!r} is in the README but not shown")
        elif box["y"] + box["height"] - top > height:
            below = round(box["y"] + box["height"] - top - height)
            problems.append(f"~ the payoff {what!r} ends {below}px below the README's first screen ({height}px)")
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ref", help="check the README at this commit instead of the default branch")
    ap.add_argument("--file", help="check a saved HTML page instead of github.com")
    ap.add_argument("--config", default=str(CONFIG))
    ap.add_argument("--shot", default="findability.png")
    args = ap.parse_args(argv)
    repo, width, height, payoffs = load_config(args.config)
    if args.file:
        url = Path(args.file).resolve().as_uri()
    elif args.ref:
        url = f"https://github.com/{repo}/blob/{args.ref}/README.md"
    else:
        url = f"https://github.com/{repo}"
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("FINDABILITY_CHROME") or None)
        page = browser.new_page(viewport={"width": width, "height": height})
        page.goto(url, wait_until="load", timeout=60_000)
        problems = check(page, height, payoffs)
        page.screenshot(path=args.shot)
        browser.close()
    if problems:
        print("\n".join(problems))
        print(f"What the first screen shows: {args.shot}")
        return 1
    print(f"ok: every payoff is on the README's first screen at {width}x{height} ({url})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
