"""The undo guard for the robot room move (.github/room_guard.py), on a copy of the repo's files: no network."""
import importlib.util
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("room_guard", ROOT / ".github" / "room_guard.py")
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)


def copy(tmp_path):
    for name in guard.KEPT:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    return tmp_path


def test_the_room_move_is_in_place_today():
    assert guard.gone() == [] and guard.main(off="") == 0


def test_a_fake_revert_is_stopped_until_front_desk_is_off(tmp_path, capsys):
    # CH 12-12: "it should be visible if the choice is ever made"
    root = copy(tmp_path)
    desk = root / ".github" / "front_desk.py"
    desk.write_text(desk.read_text(encoding="utf-8").replace(guard.KEPT[".github/front_desk.py"], ""), encoding="utf-8")
    assert guard.main(root, off="") == 1
    assert "Turn FRONT_DESK_OFF on first, then undo." in capsys.readouterr().out
    assert guard.main(root, off="true") == 0


def test_the_check_runs_on_every_pull_request():
    flow = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    job = flow.split("\n  room-guard:\n", 1)[1]
    assert "python3 .github/room_guard.py" in job and "vars.FRONT_DESK_OFF" in job
