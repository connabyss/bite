"""End-to-end free check on a tiny Deno project (skipped when Deno is not installed)."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RECENT = str(Path(__file__).resolve().parent.parent / "recent.py")
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]

START = {
    "deno.json": "{}\n",
    "shop.ts": (
        "export const total = (xs: number[]): number => xs.reduce((a, b) => a + b, 0);\n"
        "export const label = (name: string): string => name;\n"
    ),
    "shop_test.ts": (
        "import { total } from './shop.ts';\n\n"
        "Deno.test('total of one', () => {\n"
        "  if (total([1]) !== 1) throw new Error('expected 1');\n"
        "});\n"
    ),
}
GUARDED = {
    "shop.ts": (
        "export const total = (xs: number[]): number =>\n"
        "  Math.round(xs.reduce((a, b) => a + b, 0) * 100) / 100;\n"
        "export const label = (name: string): string => name;\n"
    ),
    "rounding_test.ts": (
        "import { total } from './shop.ts';\n\n"
        "Deno.test('total rounds to cents', () => {\n"
        "  if (total([0.1, 0.2]) !== 0.3) throw new Error('expected 0.3');\n"
        "});\n"
    ),
}
UNGUARDED = {
    "shop.ts": GUARDED["shop.ts"].replace("(name: string): string => name;", "(name: string): string => name.trim();"),
}


def make_project(root: Path) -> Path:
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    for message, files in (("Start", START), ("Fix total rounding", GUARDED), ("Fix label whitespace", UNGUARDED)):
        for name, text in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text, encoding="utf-8", newline="\n")
        subprocess.run([*GIT, "add", "-A"], cwd=root, check=True)
        subprocess.run([*GIT, "commit", "-q", "-m", message], cwd=root, check=True)
    return root


@pytest.mark.skipif(shutil.which("deno") is None, reason="needs Deno")
def test_bite_tells_a_guarded_deno_fix_from_an_unguarded_one(tmp_path):
    root = make_project(tmp_path / "deno_shop")
    p = subprocess.run(
        [sys.executable, RECENT, "--free", "--json"],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    result = {c["subject"]: c["result"] for c in json.loads(p.stdout)["commits"]}
    assert result == {"Fix total rounding": "noticed", "Fix label whitespace": "no_test_noticed"}, (result, p.stderr)
