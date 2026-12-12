"""The pre-commit hook is part of Bite's public interface."""

import re
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent


def test_bite_live_pre_commit_hook_is_registered():
    manifest = (KIT / ".pre-commit-hooks.yaml").read_text(encoding="utf-8")

    assert re.search(r"(?m)^- id: bite-live$", manifest)
    # --staged (robot-room issue 2): a new test file nobody added to the commit is not evidence for it
    assert re.search(r"(?m)^  entry: bite live --staged$", manifest)
    assert re.search(r"(?m)^  pass_filenames: false$", manifest)
    # language: python runs the hook in pre-commit's own venv, where the project's test
    # runner isn't installed: Bite can't check, exits 0 and the hook shows Passed.
    assert re.search(r"(?m)^  language: system$", manifest)
    assert not re.search(r"(?m)^  language: python$", manifest)
    assert re.search(r"(?m)^  always_run: true$", manifest)
