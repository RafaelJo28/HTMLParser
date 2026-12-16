"""Tests for the fixer: diagnostics turned into text edits."""

from __future__ import annotations

import pytest

import fixer
from fixer import fix
from ll1_parser import check


def labels(result):
    return [(f.kind, f.confidence) for f in result.fixes]


# ---------------------------------------------------------------- core


def test_valid_input_unchanged():
    with open("examples/valid.html", encoding="utf-8") as fh:
        src = fh.read()
    r = fix(src)
    assert r.source == src
    assert r.fixes == [] and r.remaining == [] and r.passes == 0


@pytest.mark.parametrize("src", ["", "   \n", "<p>héllo</p>", "<p>a</p>\r\n<p>b</p>\r\n"])
def test_clean_edge_inputs_unchanged(src):
    assert fix(src).source == src


def test_error_without_a_rule_is_left_in_remaining(monkeypatch):
    monkeypatch.setitem(fixer.RULES, "void-end-tag", lambda ctx, e: None)
    r = fix("<br></br>")
    assert [e.kind for e in r.remaining] == ["void-end-tag"]
    assert r.source == "<br></br>"


def test_ctx_offsets_roundtrip_crlf_and_unicode():
    ctx = fixer.Ctx("é\r\n<p>x</p>")
    assert ctx.offset(2, 1) == 3
    assert ctx.pos(3) == (2, 1)
