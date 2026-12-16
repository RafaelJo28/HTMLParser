"""Tests for grammar.py: FIRST/FOLLOW, parse table, LL(1) conflict check."""

from __future__ import annotations

import pytest

from grammar import EOF, EPS, HTML_GRAMMAR, Grammar, GrammarError
from lexer import TokenType


def test_html_grammar_is_ll1():
    assert HTML_GRAMMAR.is_ll1()
    assert HTML_GRAMMAR.conflicts == []


def test_terminals_are_exactly_the_lexer_token_types():
    assert set(HTML_GRAMMAR.terminals) == {t.name for t in TokenType}


def test_first_sets():
    F = HTML_GRAMMAR.first
    assert F["Content"] == {"TEXT", "RAWTEXT", "COMMENT", "DOCTYPE",
                            "TAG_OPEN", "VOID_OPEN", EPS}
    assert F["Element"] == {"TAG_OPEN", "VOID_OPEN"}
    assert F["AttrValue"] == {"EQ", EPS}


def test_follow_sets():
    FO = HTML_GRAMMAR.follow
    assert FO["Content"] == {"END_TAG", EOF}
    assert FO["Attrs"] == {"TAG_END", "SELF_CLOSE"}
    assert FO["Document"] == {EOF}


def test_textbook_expression_grammar():
    # Dragon book expression grammar after removing left recursion.
    g = Grammar("E", [
        ("E", ["T", "E'"]), ("E'", ["+", "T", "E'"]), ("E'", []),
        ("T", ["F", "T'"]), ("T'", ["*", "F", "T'"]), ("T'", []),
        ("F", ["(", "E", ")"]), ("F", ["id"]),
    ])
    assert g.first["E"] == {"(", "id"}
    assert g.follow["E'"] == {")", EOF}
    assert g.follow["T'"] == {"+", ")", EOF}
    assert g.follow["F"] == {"+", "*", ")", EOF}
    assert g.is_ll1()


def test_first_first_conflict_is_detected():
    g = Grammar("S", [("S", ["a", "b"]), ("S", ["a", "c"])])
    assert not g.is_ll1()
    assert g.conflicts[0][:2] == ("S", "a")
    with pytest.raises(GrammarError):
        g.check()


def test_first_follow_conflict_is_detected():
    g = Grammar("S", [("S", ["A", "a"]), ("A", ["a"]), ("A", [])])
    assert not g.is_ll1()


def test_left_recursion_is_detected():
    assert not Grammar("E", [("E", ["E", "+", "id"]), ("E", ["id"])]).is_ll1()


def test_void_elements_need_their_own_token():
    # If void and normal start tags shared one token, the grammar would need
    # two tokens of lookahead and would not be LL(1).
    g = Grammar("Element", [
        ("Element", ["OPEN", "TAG_END", "Content", "END_TAG"]),
        ("Element", ["OPEN", "TAG_END"]),
        ("Content", []),
    ])
    assert not g.is_ll1()
