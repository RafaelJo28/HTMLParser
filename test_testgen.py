"""Tests for testgen.py: generated pages are valid, injected errors are found."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from ll1_parser import check
from testgen import KINDS, generate, inject

HERE = Path(__file__).resolve().parent


@pytest.mark.parametrize("n", [1, 10, 100, 1000])
def test_generated_pages_have_no_errors(n):
    for seed in range(10):
        assert check(generate(n, seed))[1] == []


def test_generation_is_deterministic():
    assert generate(200, 7) == generate(200, 7)
    assert generate(200, 7) != generate(200, 8)


def test_size_grows_with_elements():
    assert len(generate(1000, 0)) > 5 * len(generate(100, 0))


def test_generated_pages_cover_the_subset():
    src = generate(500, 3)
    for piece in ("<!DOCTYPE html>", "<script>", "<style>", "<!--", "<br>", "<img ",
                  "/>", "data-k=", "title='", " required", "&"):
        assert piece in src, piece


@pytest.mark.parametrize("kind", list(KINDS))
def test_each_injection_is_reported_where_it_was_planted(kind):
    for seed in range(25):
        src = generate(80, 100 + seed)
        bad, inj = inject(src, kind, seed)
        assert bad != src
        assert inj.kind == kind and inj.line in inj.fault_lines
        errors = check(bad)[1]
        assert any(e.kind in inj.expected and
                   any(abs(e.line - f) <= 1 for f in inj.fault_lines)
                   for e in errors), (kind, seed, inj, errors[:5])


def test_unknown_kind():
    with pytest.raises(ValueError):
        inject(generate(10), "no-such-kind")


def run(*args, cwd=HERE):
    return subprocess.run([sys.executable, str(HERE / "testgen.py"), *args],
                          capture_output=True, text=True, cwd=str(cwd))


def test_cli_generate_and_inject(tmp_path):
    page = tmp_path / "p.html"
    bad = tmp_path / "b.html"
    assert run("generate", "--elements", "50", "--seed", "4", "-o", str(page)).returncode == 0
    r = run("inject", str(page), "--kind", "duplicate-id", "-o", str(bad))
    assert r.returncode == 0
    info = json.loads(r.stderr)
    assert info["expected"] == ["duplicate-id"]
    assert bad.read_text() != page.read_text()


def test_cli_corpus(tmp_path):
    r = run("corpus", str(tmp_path / "c"), "--docs", "2", "--elements", "40")
    assert r.returncode == 0
    manifest = json.loads((tmp_path / "c" / "manifest.json").read_text())
    assert len(manifest) == 2 * (1 + len(KINDS))
    assert (tmp_path / "c" / manifest[1]["file"]).exists()


def test_cli_kinds_and_missing_file(tmp_path):
    out = run("kinds").stdout
    assert all(k in out for k in KINDS)
    assert run("inject", str(tmp_path / "nope.html"), "--kind", "stray-lt").returncode == 2
