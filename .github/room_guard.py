"""Undoing the robot room move? This check stops it until the Robot manager is switched off.

The board and CH's nightly note moved to the private robot room (bite PR 437). The old code has no "moved" guard,
so undoing the move while the Robot manager still runs would rebuild the full board in public and ping CH there.
A revert of that pull request can't keep a warning inside the code it takes out, so the warning lives here, in a
check that every pull request runs: if the room move is gone and FRONT_DESK_OFF isn't true, it fails.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAY = "Turn FRONT_DESK_OFF on first, then undo."
# what the room move leaves in each file: the public board's moved marker, and the room's own token
KEPT = {".github/front_desk.py": "<!-- moved-to-the-robot-room -->",
        ".github/workflows/front-desk.yml": "repositories: robot-room"}


def gone(root=ROOT):
    """The files where the room move is missing (empty: it's all there)."""
    out = []
    for name, mark in KEPT.items():
        f = root / name
        if not f.exists() or mark not in f.read_text(encoding="utf-8"):
            out.append(name)
    return out


def main(root=ROOT, off=None):
    off = (os.environ.get("FRONT_DESK_OFF", "") if off is None else off).strip().lower() == "true"
    missing = gone(root)
    if not missing:
        print("room move: still in place")
        return 0
    if off:
        print(f"room move undone in {', '.join(missing)}, and FRONT_DESK_OFF is on: OK to merge")
        return 0
    print(f"::error::{SAY} This pull request undoes the robot room move ({', '.join(missing)}) while the Robot "
          f"manager still runs, so it would rebuild the board in public. Set the repo variable FRONT_DESK_OFF to "
          f"true, then run this check again.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
