"""The demo SVG generator runs on every Python Bite supports (3.10 can't read a backslash inside an f-string)."""
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "assets" / "make_demo_svg.py"


def test_the_demo_svg_generator_runs_and_marks_bold_text(tmp_path):
    out = tmp_path / "demo.svg"
    subprocess.run([sys.executable, str(SCRIPT), str(out)], check=True, capture_output=True, text=True)
    svg = out.read_text(encoding="utf-8")
    assert svg.lstrip().startswith("<svg")
    assert '<tspan fill="' in svg
    assert ' font-weight="bold">' in svg
