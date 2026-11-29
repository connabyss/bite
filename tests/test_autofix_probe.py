import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from autofix_probe import average, clamp  # noqa: E402


def test_average_empty_is_zero():
    assert average([]) == 0.0


def test_clamp_uses_high_bound():
    assert clamp(5, 0, 10) == 5
    assert clamp(15, 0, 10) == 10
    assert clamp(-3, 0, 10) == 0
