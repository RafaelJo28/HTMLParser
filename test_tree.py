"""Tests for the tree builder, driven through simple_driver.check."""

from __future__ import annotations

from ll1_parser import check
from tree import Attr, CheckError, TreeBuilder


# ---------------------------------------------------------------- basics


def test_well_formed_document_no_errors():
    document, errors = check("<!DOCTYPE html><html><p>hi</p></html>")
    assert errors == []
    assert document.kind == "document"
    doctype = document.children[0]
    assert doctype.kind == "doctype"
    assert doctype.value == "html"
    html = document.children[1]
    assert html.kind == "element"
    assert html.name == "html"
    p = html.children[0]
    assert p.kind == "element"
    assert p.name == "p"
    text = p.children[0]
    assert text.kind == "text"
    assert text.value == "hi"


def test_void_and_self_closed_are_leaves():
    document, errors = check("<div><br/><span/>x</div>")
    assert errors == []
    div = document.children[0]
    br, span, x = div.children
    assert br.kind == "element" and br.name == "br" and br.children == []
    assert span.kind == "element" and span.name == "span" and span.children == []
    assert x.kind == "text" and x.value == "x"
    # Nothing left on the stack: following siblings attach to the parent.


def test_missing_div_at_eof():
    document, errors = check("<div><p>x</p>")
    assert len(errors) == 1
    assert errors[0].kind == "unclosed-element"
    assert errors[0].message == "<div> opened here is never closed before end of file"
    assert (errors[0].line, errors[0].col) == (1, 1)


def test_several_unclosed_at_eof_sorted_by_position():
    document, errors = check("<div><span><b>")
    # Reported innermost first by builder, then sorted by position.
    kinds = [e.kind for e in errors]
    assert kinds == ["unclosed-element", "unclosed-element", "unclosed-element"]
    positions = [(e.line, e.col) for e in errors]
    assert positions == sorted(positions)
    assert positions[0] == (1, 1)  # div
    assert positions[1] == (1, 6)  # span
    assert positions[2] == (1, 12)  # b


def test_end_tag_closes_outer_while_inner_open():
    document, errors = check("<div><span>x</div>")
    assert len(errors) == 1
    assert errors[0].kind == "unclosed-element"
    assert "(implicitly closed by </div> at 1:13)" in errors[0].message
    div = document.children[0]
    assert div.name == "div"
    assert div.children[0].name == "span"


def test_on_end_return_values():
    builder = TreeBuilder()
    # Normal match.
    builder.on_open("div", [], 1, 1)
    assert builder.on_end("div", 1, 6) == 1
    assert builder.stack == []
    # Void end tag: void elements are never pushed (leaf=True).
    builder.on_open("br", [], 1, 1, leaf=True)
    assert builder.on_end("br", 1, 5) == 0
    assert builder.stack == []
    # Stray end tag.
    assert builder.on_end("p", 1, 1) == 0
    assert builder.stack == []


def test_on_end_outer_while_inner_open_return_2():
    # 4a: </div> closes an outer div while a <span> is open.
    builder = TreeBuilder()
    builder.on_open("div", [], 1, 1)
    builder.on_open("span", [], 1, 6)
    assert builder.on_end("div", 1, 13) == 2
    assert builder.stack == []
    assert len(builder.errors) == 1
    err = builder.errors[0]
    assert err.kind == "unclosed-element"
    assert (err.line, err.col) == (1, 6)


def test_stray_end_tag_and_br_reported():
    document, errors = check("x<br>y</br></p>z")
    assert len(errors) == 2
    kinds = [e.kind for e in errors]
    assert "void-end-tag" in kinds
    assert "stray-end-tag" in kinds
    # Tree unchanged: text nodes only.
    assert document.children[0].kind == "text"
    assert document.children[0].value == "x"


def test_duplicate_attribute():
    document, errors = check('<a href="1" href="2"></a>')
    assert len(errors) == 1
    assert errors[0].kind == "duplicate-attribute"
    assert errors[0].message == 'duplicate attribute "href" on <a>; the first value is kept'
    assert errors[0].col > 1  # second attribute's position
    a = document.children[0]
    assert len(a.attrs) == 1
    assert a.attrs[0].name == "href"
    assert a.attrs[0].value == "1"


def test_duplicate_id():
    document, errors = check('<div id="x"></div><span id="x"></span>')
    assert len(errors) == 1
    assert errors[0].kind == "duplicate-id"
    assert errors[0].message == 'id "x" was first used at 1:6'
    assert errors[0].line == 1
    assert errors[0].col > 20


def test_id_case_and_empty():
    document, errors = check('<div id="X"></div><span id="x"></span><span id=""></span>')
    assert errors == []


def test_attribute_without_value():
    document, errors = check("<input disabled>")
    assert errors == []
    inp = document.children[0]
    assert inp.attrs[0].name == "disabled"
    assert inp.attrs[0].value is None


def test_text_comment_doctype_script():
    document, errors = check("<!DOCTYPE html><!-- c --><script>alert(1)</script>")
    assert errors == []
    assert document.children[0].kind == "doctype"
    assert document.children[0].value == "html"
    assert document.children[1].kind == "comment"
    assert document.children[1].value == " c "
    script = document.children[2]
    assert script.kind == "element"
    rt = script.children[0]
    assert rt.kind == "rawtext"
    assert rt.value == "alert(1)"


def test_lexer_errors_merged_and_sorted():
    document, errors = check("a < b <!-- open")
    kinds = [e.kind for e in errors]
    assert "stray-lt" in kinds
    assert "eof-in-comment" in kinds
    positions = [(e.line, e.col) for e in errors]
    assert positions == sorted(positions)


def test_5000_levels_no_recursion_error():
    src = "<div>" * 5000 + "</div>" * 5000
    document, errors = check(src)
    assert errors == []
    # The innermost div is the last child chain.
    node = document
    for _ in range(5000):
        node = node.children[0]
    assert node.name == "div"
    assert node.children == []


def test_stray_end_tag_speed_regression():
    # 4b: stray end tags must not scan the whole stack.
    import time

    src = "<div>" * 20000 + "</x>" * 20000
    start = time.time()
    document, errors = check(src)
    elapsed = time.time() - start
    assert elapsed < 5, f"took {elapsed:.2f}s"
    kinds = [e.kind for e in errors]
    assert kinds.count("stray-end-tag") == 20000
    assert kinds.count("unclosed-element") == 20000


# ---------------------------------------------------------------- related positions


def test_unclosed_related_points_at_closing_tag():
    _, errors = check("<div><p>text</div>")
    e = [x for x in errors if x.kind == "unclosed-element"][0]
    assert (e.line, e.col) == (1, 6)
    assert e.related == (1, 13)


def test_unclosed_related_at_eof():
    _, errors = check("<div>x")
    assert errors[0].related == (1, 7)


def test_stray_related_is_innermost_open_element():
    _, errors = check("<div><em>a</span></div>")
    e = [x for x in errors if x.kind == "stray-end-tag"][0]
    assert e.related == (1, 6)


def test_stray_related_none_at_top_level():
    _, errors = check("</b>")
    assert errors[0].related is None
