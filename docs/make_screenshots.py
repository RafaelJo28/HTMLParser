"""Render the program manual's screenshots by running each command for real.

    pip install pillow
    python docs/make_screenshots.py      # -> docs/screenshots/*.png

Each image shows a prompt line with the command, then its actual output
(stdout and stderr interleaved, as a terminal shows them).
"""

from __future__ import annotations

import os
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "screenshots")
FONT_PATHS = ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
              "C:/Windows/Fonts/consola.ttf", "/System/Library/Fonts/Menlo.ttc"]
BG, FG, PROMPT, ERR, BAR = "#1e1e1e", "#d4d4d4", "#6a9955", "#f48771", "#323233"
SIZE, PAD = 15, 18

SHOTS = [
    ("01_check_valid", "python cli.py examples/valid.html --tree", None),
    ("02_check_errors", "python cli.py examples/broken.html", None),
    ("03_json", "python cli.py examples/valid.html --json", 30),
    ("04_tokens", "python lexer.py examples/valid.html", 26),
    ("05_grammar", "python grammar.py", None),
    ("06_trace", "python ll1_parser.py examples/broken.html --trace", 24),
    ("07_testgen_kinds", "python testgen.py kinds", None),
    ("08_testgen_inject",
     "python testgen.py generate --elements 40 --seed 1 -o page.html && "
     "python testgen.py inject page.html --kind duplicate-id -o bad.html && "
     "python cli.py bad.html", None),
    ("09_tests", "python -m pytest -q", None),
]


def font():
    for p in FONT_PATHS:
        if os.path.exists(p):
            return ImageFont.truetype(p, SIZE)
    return ImageFont.load_default()


def run(cmd: str) -> str:
    shell_cmd = cmd.replace("python ", f'"{sys.executable}" ')
    env = dict(os.environ, PYTHONUNBUFFERED="1")  # keep stdout/stderr in terminal order
    r = subprocess.run(shell_cmd, shell=True, cwd=ROOT, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True, env=env)
    return r.stdout.rstrip("\n")


def render(name: str, cmd: str, max_lines: int | None) -> None:
    out = run(cmd).splitlines()
    if max_lines and len(out) > max_lines:
        out = out[:max_lines] + [f"... ({len(out) - max_lines} more lines)"]
    f = font()
    shown_cmd = cmd.replace(" && ", " &&\n  ")
    lines = [("$ " + l if i == 0 else l, PROMPT) for i, l in enumerate(shown_cmd.splitlines())]
    for l in out:
        bad = ": error" in l or "error(s)" in l or any(
            k in l for k in ("unclosed-", "stray-", "duplicate-", "void-end", "unterminated", "syntax-error"))
        lines.append((l, ERR if bad and not l.startswith(("    ", "  ", "#")) else FG))
    cw = f.getbbox("M")[2]
    lh = int(SIZE * 1.45)
    width = min(1400, max(640, PAD * 2 + cw * max(len(t) for t, _ in lines)))
    height = PAD * 2 + 28 + lh * len(lines)
    img = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, width, 28], fill=BAR)
    for i, c in enumerate(("#ff5f56", "#ffbd2e", "#27c93f")):
        d.ellipse([12 + i * 20, 9, 24 + i * 20, 21], fill=c)
    y = 28 + PAD
    for text, color in lines:
        d.text((PAD, y), text, font=f, fill=color)
        y += lh
    img.save(os.path.join(OUT, name + ".png"))


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    for name, cmd, max_lines in SHOTS:
        render(name, cmd, max_lines)
        print("wrote", name)
    for tmp in ("page.html", "bad.html"):
        p = os.path.join(ROOT, tmp)
        if os.path.exists(p):
            os.remove(p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
