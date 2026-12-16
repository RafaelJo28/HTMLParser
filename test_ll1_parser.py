"""Tests for ll1_parser.py."""

from __future__ import annotations

import random

import pytest

import simple_driver
from ll1_parser import check, parse
from output import to_dict


def kinds(errors):
    return [e.kind for e in errors]


def test_valid_document():
    r = parse('<!DOCTYPE html><html><body><p id="a">x<br>y</p>'
              '<img src=a /><script>if (a<b) {}</script></body></html>')
    assert r.errors == [] and r.syntax_errors == []


def test_tree_shape():
    doc, errors = check('<ul><li>a</li><li>b<br></li></ul>')
    assert errors == []
    ul = doc.children[0]
    assert [c.name for c in ul.children] == ["li", "li"]
    assert ul.children[1].children[1].name == "br"


def test_attributes_reach_the_tree_builder():
    doc, errors = check('<input disabled value="v" id=x>')
    assert errors == []
    assert [(a.name, a.value) for a in doc.children[0].attrs] == [
        ("disabled", None), ("value", "v"), ("id", "x")]


def test_self_closing_normal_element_is_a_leaf():
    doc, errors = check("<div/><p>x</p>")
    assert errors == [] and doc.children[0].children == []


def test_missing_end_tag_reported_once_by_name():
    _, errors = check("<div><p>text</div>")
    assert kinds(errors) == ["unclosed-element"]


def test_stray_end_tag_keeps_parsing():
    doc, errors = check("<p>a</p></div><b>after</b>")
    assert kinds(errors) == ["stray-end-tag"]
    assert doc.children[-1].name == "b"


def test_lexer_error_is_not_reported_twice():
    _, errors = check('<a b=>x</a>')
    assert kinds(errors) == ["missing-attr-value"]
    _, errors = check('<div class="y"')
    assert "syntax-error" not in kinds(errors)


def test_semantic_errors_come_from_tree_builder():
    _, errors = check('<p id="a" id="b">x</p><i id=a></i></br>')
    assert set(kinds(errors)) == {"duplicate-attribute", "duplicate-id", "void-end-tag"}


def test_trace_mode():
    r = parse("<b>x</b>", trace=True)
    assert r.trace[0].action.startswith("Document →")
    assert r.trace[-1].action == "match EOF"
    assert "END_TAG b" in r.format_trace()


def test_parse_tree():
    r = parse("<b>x</b>", parse_tree=True)
    text = r.parse_tree.pretty()
    assert "TagRest" in text and "END_TAG 'b'" in text


def test_deep_nesting_has_no_recursion_limit():
    n = 20000
    r = parse("<div>" * n + "</div>" * n, parse_tree=True)
    assert len(r.errors) == 0
    opens, todo = 0, [r.parse_tree]
    while todo:
        node = todo.pop()
        opens += node.symbol == "TAG_OPEN" and node.token is not None
        todo.extend(node.children)
    assert opens == n


ALPHABET = ["<div>", "</div>", "<p>", "</p>", "<br>", "</br>", "<img src=x/>",
            "<a href=\"x\">", "</a>", "text", " ", "\n", "<!-- c -->", "<!DOCTYPE html>",
            "<script>x<y</script>", "<", ">", "/", "=", "\"", "'", "&amp;", "&x",
            "<p id=a id=a>", "<div class=", "</", "<!--", "</span>"]


@pytest.mark.parametrize("seed", range(5))
def test_same_tree_and_errors_as_simple_driver(seed):
    """Apart from its own syntax errors, the LL(1) parser must build the same
    tree and report the same errors as the stand-in driver."""
    rnd = random.Random(seed)
    for _ in range(400):
        src = "".join(rnd.choice(ALPHABET) for _ in range(rnd.randint(0, 25)))
        d1, e1 = simple_driver.check(src)
        d2, e2 = check(src)
        assert to_dict(d1) == to_dict(d2), src
        assert [str(e) for e in e1] == [str(e) for e in e2 if e.kind != "syntax-error"], src


# The lexer never emits these token orders, so build them by hand to check
# the parser's own syntax errors and recovery.
from lexer import Token, TokenType as T  # noqa: E402
from ll1_parser import LL1Parser  # noqa: E402


def toks(*spec):
    return [Token(t, v, 1, i + 1) for i, (t, v) in enumerate(spec)] + [
        Token(T.EOF, "", 1, len(spec) + 1)]


def test_own_syntax_error_value_without_equals():
    r = LL1Parser().parse(toks((T.TAG_OPEN, "a"), (T.ATTR_NAME, "href"),
                               (T.ATTR_VALUE, "x"), (T.TAG_END, ">"),
                               (T.END_TAG, "a")))
    assert len(r.syntax_errors) == 1
    assert r.syntax_errors[0].col == 3
    assert [(a.name, a.value) for a in r.document.children[0].attrs] == [("href", None)]


def test_own_syntax_error_stray_tag_end_is_skipped():
    r = LL1Parser().parse(toks((T.TEXT, "a"), (T.TAG_END, ">"), (T.TEXT, "b")))
    assert len(r.syntax_errors) == 1
    assert [c.value for c in r.document.children] == ["a", "b"]


def test_no_cascade_after_one_error():
    r = LL1Parser().parse(toks((T.TAG_OPEN, "a"), (T.EQ, "="), (T.EQ, "="),
                               (T.ATTR_VALUE, "x"), (T.TAG_END, ">"), (T.END_TAG, "a")))
    assert len(r.syntax_errors) == 1
