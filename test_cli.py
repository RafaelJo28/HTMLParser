"""Tests for cli.py using subprocess."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def run_cli(tmp_path: Path, filename: str, args: list[str], content: str):
    file_path = tmp_path / filename
    file_path.write_text(content, encoding="utf-8")
    return subprocess.run(
        [sys.executable, "cli.py", str(file_path)] + args,
        capture_output=True,
        text=True,
        cwd=str(Path(__file__).resolve().parent),
    )


def test_clean_file(tmp_path):
    result = run_cli(tmp_path, "clean.html", [], "<p>hi</p>")
    assert result.returncode == 0
    assert "no errors" in result.stderr
    assert result.stdout == ""


def test_file_with_errors(tmp_path):
    result = run_cli(tmp_path, "bad.html", [], "<p>hi</div>")
    assert result.returncode == 1
    file_path = str(tmp_path / "bad.html")
    expected = [
        f"{file_path}:1:1: unclosed-element: <p> opened here is never closed before end of file",
        f"{file_path}:1:6: stray-end-tag: </div> has no matching start tag",
        "2 error(s)",
    ]
    assert result.stderr.splitlines() == expected


def test_json_and_tree(tmp_path):
    result = run_cli(tmp_path, "t.html", ["--json", "--tree"], "<p id=\"x\">hi</p>")
    assert result.returncode == 0
    assert result.stdout.startswith("document")
    json_start = result.stdout.find("{")
    assert json_start != -1
    json.loads(result.stdout[json_start:])


def test_missing_file(tmp_path):
    missing = tmp_path / "nope.html"
    result = subprocess.run(
        [sys.executable, "cli.py", str(missing)],
        capture_output=True,
        text=True,
        cwd=str(Path(__file__).resolve().parent),
    )
    assert result.returncode == 2
