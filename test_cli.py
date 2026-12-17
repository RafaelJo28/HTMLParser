"""Tests for cli.py using subprocess."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def run_cli(tmp_path: Path, filename: str, args: list[str], content: str):
    file_path = tmp_path / filename
    file_path.write_bytes(content.encode("utf-8"))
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


# ---------------------------------------------------------------- --fix


def test_fix_prints_corrected_html_and_a_report(tmp_path):
    result = run_cli(tmp_path, "bad.html", ["--fix"], "<br></br>\n<p>a\n")
    assert result.returncode == 1
    assert result.stdout == "<br>\n<p>a</p>\n"
    file_path = str(tmp_path / "bad.html")
    lines = result.stderr.splitlines()
    assert f"{file_path}:1:5: fixed (safe) void-end-tag: removed </br>" in lines
    assert lines[-1] == "2 error(s) found, 2 edit(s) made (2 safe, 0 guess), 0 error(s) left"


def test_fix_on_a_clean_file_prints_it_unchanged(tmp_path):
    result = run_cli(tmp_path, "ok.html", ["--fix"], "<p>hi</p>\n")
    assert result.returncode == 0
    assert result.stdout == "<p>hi</p>\n"
    assert "no errors" in result.stderr


def test_fix_output_file(tmp_path):
    out = tmp_path / "fixed.html"
    result = run_cli(tmp_path, "bad.html", ["--fix", "-o", str(out)], "<p>a\r\n")
    assert result.returncode == 1
    assert result.stdout == ""
    assert out.read_bytes() == b"<p>a</p>\r\n"
    assert (tmp_path / "bad.html").read_bytes() == b"<p>a\r\n"


def test_fix_refuses_to_overwrite_the_input(tmp_path):
    src = tmp_path / "bad.html"
    other_spelling = str(tmp_path / "." / "bad.html")
    result = run_cli(tmp_path, "bad.html", ["--fix", "-o", other_spelling], "<p>a")
    assert result.returncode == 2
    assert "input file" in result.stderr
    assert src.read_text(encoding="utf-8") == "<p>a"


def test_fix_diff(tmp_path):
    result = run_cli(tmp_path, "bad.html", ["--fix", "--diff"], "<br></br>\n")
    assert result.returncode == 1
    assert result.stdout.startswith("--- ")
    assert "-<br></br>" in result.stdout and "+<br>" in result.stdout


def test_fix_option_conflicts(tmp_path):
    for args in (["-o", "x.html"], ["--diff"], ["--fix", "--tree"], ["--fix", "--json"]):
        result = run_cli(tmp_path, "bad.html", args, "<p>a")
        assert result.returncode == 2, args


def test_fix_diff_without_a_final_newline(tmp_path):
    result = run_cli(tmp_path, "bad.html", ["--fix", "--diff"], "<p>a")
    lines = result.stdout.split("\n")
    assert "-<p>a" in lines and "+<p>a</p>" in lines
    assert "\\ No newline at end of file" in lines


def test_fix_reports_where_an_error_was_left(tmp_path, monkeypatch):
    import cli
    import fixer
    monkeypatch.setitem(fixer.RULES, "void-end-tag", lambda ctx, e: None)
    (tmp_path / "bad.html").write_text("<p>a</p>\n<br></br>\n", encoding="utf-8")
    import io, contextlib
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        cli.main([str(tmp_path / "bad.html"), "--fix"])
    assert "bad.html:2:5: not fixed: void-end-tag" in err.getvalue()
