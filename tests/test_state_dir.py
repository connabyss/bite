"""repo.state_dir: where Bite keeps its own notes about a project (inside the git folder, so commits never see them)."""

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import repo  # noqa: E402


def run(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def make_repo(path):
    path.mkdir()
    run(path, "init", "-q")
    run(path, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "first")
    return path


def test_state_dir_lives_inside_the_git_folder(tmp_path):
    root = make_repo(tmp_path / "proj")
    d = repo.state_dir(root)
    assert d == root / ".git" / "bite" and d.is_dir()
    assert repo.state_dir(root) == d  # asking twice is fine


def test_state_dir_in_a_linked_worktree_uses_that_worktrees_git_folder(tmp_path):
    root = make_repo(tmp_path / "proj")
    other = tmp_path / "other"
    run(root, "worktree", "add", "-q", str(other))
    d = repo.state_dir(other)  # .git is a file here, not a folder
    assert d.is_dir() and d.name == "bite"
    assert d.parent.parent.name == "worktrees"


def test_state_dir_outside_git_falls_back_to_dot_git_under_the_folder(tmp_path):
    d = repo.state_dir(tmp_path)
    assert d == tmp_path / ".git" / "bite" and d.is_dir()
