"""Tests for output.py."""

from __future__ import annotations

import json

from output import format_tree, to_dict, to_json
from ll1_parser import check


def test_to_dict_and_to_json_small():
    document, errors = check("<p id=\"x\">hi</p>")
    assert errors == []
    d = to_dict(document)
    assert d == {
        "type": "document",
        "children": [
            {
                "type": "element",
                "name": "p",
                "attrs": {"id": "x"},
                "line": 1,
                "col": 1,
                "children": [{"type": "text", "value": "hi", "line": 1, "col": 11}],
            }
        ],
    }
    s = to_json(document)
    assert json.loads(s) == d
    # Non-ASCII preserved.
    document2, _ = check("<p>héllo</p>")
    s2 = to_json(document2)
    assert "héllo" in s2


def test_format_tree_exact():
    document, errors = check("<p id=\"x\">hi</p>")
    assert errors == []
    out = format_tree(document)
    expected = "\n".join(
        [
            "document",
            "  <p id=\"x\"> @1:1",
            "    text 'hi' @1:11",
        ]
    )
    assert out == expected


def test_whitespace_skipping():
    document, errors = check("<p>   </p>")
    assert errors == []
    assert format_tree(document) == "document\n  <p> @1:1"
    assert (
        format_tree(document, show_whitespace=True)
        == "document\n  <p> @1:1\n    text '   ' @1:4"
    )


def test_long_value_truncation():
    long_value = "a" * 50
    document, errors = check(f"<p>{long_value}</p>")
    assert errors == []
    out = format_tree(document)
    expected = "    text '" + "a" * 36 + "... @1:4"
    lines = out.split("\n")
    text_lines = [l for l in lines if l.startswith("    text ")]
    assert text_lines == [expected]


def test_5000_levels_iterative():
    src = "<div>" * 5000 + "</div>" * 5000
    document, errors = check(src)
    assert errors == []
    # to_dict and format_tree must not raise RecursionError.
    d = to_dict(document)
    assert d["type"] == "document"
    out = format_tree(document)
    assert out.startswith("document")
    assert "<div>" in out


def test_to_json_matches_json_dumps():
    # 4e: byte-identical to json.dumps for several documents.
    docs = [
        check('<p id="x" disabled>hi</p>')[0],
        check('<!DOCTYPE html><!-- c --><script>alert(1)</script>')[0],
        check("<p>héllo</p>")[0],
    ]
    for document in docs:
        assert to_json(document) == json.dumps(
            to_dict(document), ensure_ascii=False, indent=2
        )
        assert to_json(document, indent=None) == json.dumps(
            to_dict(document), ensure_ascii=False, indent=None
        )


def test_to_json_5000_levels_indent_none():
    # 4f: must not raise RecursionError.
    document, errors = check("<div>" * 5000 + "</div>" * 5000)
    assert errors == []
    s = to_json(document, indent=None)
    assert isinstance(s, str)
    assert s.startswith('{"type": "document"')


def _shape(d):
    """(type, name or value, [children]) for comparing tree structure."""
    return (d["type"], d.get("name", d.get("value", "")),
            [_shape(c) for c in d.get("children", [])])


def test_to_dict_keeps_siblings_in_order():
    document, errors = check("<p>a</p><p>b</p><!-- c -->")
    assert errors == []
    assert _shape(to_dict(document)) == ("document", "", [
        ("element", "p", [("text", "a", [])]),
        ("element", "p", [("text", "b", [])]),
        ("comment", " c ", []),
    ])


def test_to_dict_matches_the_tree_on_a_full_page():
    from testgen import generate

    document, errors = check(generate(300, 5))
    assert errors == []

    def walk(node):
        name = node.name if node.kind == "element" else node.value
        kind = node.kind
        return (kind, name, [walk(c) for c in node.children])

    assert _shape(to_dict(document)) == walk(document)
    assert json.loads(to_json(document)) == to_dict(document)
