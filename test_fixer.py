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


# ---------------------------------------------------------------- rules


def run_cases(cases):
    for src, expected, expected_labels in cases:
        r = fix(src)
        assert r.remaining == [], (src, r.source, r.remaining)
        assert check(r.source)[1] == [], (src, r.source)
        if expected is not None:
            assert r.source == expected, src
        if expected_labels is not None:
            assert labels(r) == expected_labels, src


TREE_CASES = [
    ("<div><p>text</div>", "<div><p>text</p></div>", [("unclosed-element", "safe")]),
    ("<div>\n  <p>a\n</div>", "<div>\n  <p>a</p>\n</div>", [("unclosed-element", "safe")]),
    ("<div><p><b>x</div>", "<div><p><b>x</b></p></div>", [("unclosed-element", "safe")] * 2),
    ("<div>x", "<div>x</div>", [("unclosed-element", "safe")]),
    ("<div>x\n", "<div>x</div>\n", [("unclosed-element", "safe")]),
    ("<a>t</a></b>", "<a>t</a>", [("stray-end-tag", "safe")]),
    ("<div><em>a</span> b</div>", "<div><em>a</em> b</div>", [("stray-end-tag", "guess")]),
    ("<em><em>a</span></em>x", None, None),
    ("<br></br>", "<br>", [("void-end-tag", "safe")]),
    ('<a href="x" href="y">t</a>', '<a href="x">t</a>', [("duplicate-attribute", "safe")]),
    ("<p a a=1 b>t</p>", "<p a b>t</p>", [("duplicate-attribute", "safe")]),
    ('<p id="m">a</p><p id="m">b</p><p id="m">c</p>',
     '<p id="m">a</p><p id="m-2">b</p><p id="m-3">c</p>', [("duplicate-id", "guess")] * 2),
    ('<p id="m">a</p><p id="m-2">b</p><p id="m">c</p>',
     '<p id="m">a</p><p id="m-2">b</p><p id="m-3">c</p>', [("duplicate-id", "guess")]),
    ("<p id=m>a</p><p id=m>b</p>", "<p id=m>a</p><p id=m-2>b</p>", [("duplicate-id", "guess")]),
]


def test_tree_rules():
    run_cases(TREE_CASES)


def test_fix_positions_are_in_the_original_file():
    r = fix('<br></br>\n<a href="x" href="y">t</a>')
    assert [(f.line, f.col) for f in r.fixes] == [(1, 5), (2, 13)]


TAG_CASES = [
    ("<div class=x<p>hi</p></div>", "<div class=x><p>hi</p></div>", [("missing-gt", "safe")]),
    ("<p>a</p><div", "<p>a</p><div></div>", None),
    ('<a b="1"c="2">t</a>', '<a b="1" c="2">t</a>', [("missing-space", "safe")]),
    ("<p class = >t</p>", "<p class >t</p>", [("missing-attr-value", "safe")]),
    ("<p =x>t</p>", "<p x>t</p>", [("bad-attr-name", "safe")]),
    ('<a b"c>t</a>', "<a b c>t</a>", [("bad-attr-name", "safe")]),
    ("<a b/c>t</a>", "<a b c>t</a>", [("stray-slash", "safe")]),
    ("<a / b>t</a>", "<a  b>t</a>", [("stray-slash", "safe")]),
    ("<a b==x>t</a>", '<a b="=x">t</a>', [("bad-attr-value", "safe")]),
    ("<a$b>t</a$b>", "<ab>t</ab>", [("bad-tag-name", "guess")] * 2),
]


def test_tag_rules():
    run_cases(TAG_CASES)


TEXT_CASES = [
    ("if a < b", "if a &lt; b", [("stray-lt", "safe")]),
    ("fish & chips", "fish &amp; chips", [("bad-charref", "safe")]),
    ("a</>b", "ab", [("bad-end-tag", "safe")]),
    ("<p>a</p x>", "<p>a</p>", [("bad-end-tag", "safe")]),
    ("<div>\n</div\n<p>x</p>", "<div>\n</div>\n<p>x</p>", [("bad-end-tag", "guess")]),
    ("a </ b c", "a &lt;/ b c", [("bad-end-tag", "guess")]),
    ("a<!foo>b", "a<!--foo-->b", [("bogus-declaration", "safe")]),
    ("a <!foo\n<p>x</p>", "a <!--foo-->\n<p>x</p>", [("bogus-declaration", "guess")]),
    ("<!-- a -- b -->", "<!-- a - - b -->", [("bad-comment", "safe")]),
    ("<p>a</p><!-- note \n<p>b</p>", "<p>a</p><!-- note -->\n<p>b</p>",
     [("eof-in-comment", "guess")]),
    ("<!-- n <p>b</p>", "<!-- n --><p>b</p>", [("eof-in-comment", "guess")]),
    ('<p><img alt="x>\n</p>', '<p><img alt="x">\n</p>', [("unterminated-attr-value", "guess")]),
    ("<p><img alt='x/>\n</p>", "<p><img alt='x'/>\n</p>", [("unterminated-attr-value", "guess")]),
    ('<p><a href="x>text</a> <b class="y">bold</b></p>',
     '<p><a href="x">text</a> <b class="y">bold</b></p>',
     [("unterminated-attr-value", "guess")]),
    ('<a href="x\n   class="b">t</a>', '<a href="x"\n   class="b">t</a>',
     [("unterminated-attr-value", "guess")]),
    ("<!DOCTYPE html5><p>a</p>", "<!DOCTYPE html><p>a</p>", [("bad-doctype", "guess")]),
    ("<!DOCTYPE html\n<html></html>", "<!DOCTYPE html>\n<html></html>", None),
    ("<!DOCTYPE html", "<!DOCTYPE html>", None),
    ("<script>var a = 1;", "<script>var a = 1;</script>", [("eof-in-rawtext", "safe")]),
    ("<div><style>p{}", "<div><style>p{}</style></div>", None),
]


def test_text_rules():
    run_cases(TEXT_CASES)


def test_legitimate_gt_in_a_value_is_left_alone():
    src = '<p title="a > b">t</p>'
    assert fix(src).source == src


def test_gt_in_a_value_is_not_a_runaway_quote_when_only_the_tree_complains():
    r = fix('<p title="1 > 0" class="a" class="b">t</p>')
    assert r.source == '<p title="1 > 0" class="a">t</p>'
    assert labels(r) == [("duplicate-attribute", "safe")]


def test_broken_example():
    with open("examples/broken.html", encoding="utf-8") as fh:
        src = fh.read()
    r = fix(src)
    assert len(r.errors_before) == 8
    assert r.remaining == []
    assert '<p class="a">Duplicate attribute</p>' in r.source
    assert 'id="main-2"' in r.source
    assert "<br>\n" in r.source
    assert 'alt="unterminated">' in r.source
    assert r.source.endswith("</body>\n</html>\n")


# ---------------------------------------------------------------- properties

import random

from testgen import KINDS, generate, inject

SEEDS = range(5)


def injected():
    for seed in SEEDS:
        page = generate(120, seed)
        for kind in KINDS:
            bad, _ = inject(page, kind, seed)
            yield kind, page, bad


def test_injected_faults_fix_clean():
    for kind, _, bad in injected():
        r = fix(bad)
        assert r.remaining == [], kind
        assert check(r.source)[1] == [], kind


EXACT = ["void-end-tag", "stray-end-tag", "duplicate-attribute",
         "unterminated-attr-value", "unterminated-comment"]


def test_round_trip_restores_the_page_for_reversible_kinds():
    for kind, page, bad in injected():
        if kind in EXACT:
            assert fix(bad).source == page, kind


def test_fixing_twice_changes_nothing_more():
    for _, _, bad in injected():
        once = fix(bad).source
        assert fix(once).fixes == []


def shape(node):
    return [(c.name, sorted(a.name for a in c.attrs), shape(c))
            for c in node.children if c.kind == "element"]


def test_safe_fixes_keep_the_tree_the_checker_built():
    skip = {"stray-lt", "bad-charref", "bad-comment", "bogus-declaration"}
    count = 0
    for src, _, expected_labels in TREE_CASES + TAG_CASES + TEXT_CASES:
        if not expected_labels or any(c != "safe" or k in skip for k, c in expected_labels):
            continue
        assert shape(check(src)[0]) == shape(check(fix(src).source)[0]), src
        count += 1
    assert count >= 15


def test_lines_without_a_fix_are_untouched():
    with open("examples/broken.html", encoding="utf-8") as fh:
        src = fh.read()
    r = fix(src)
    before, after = src.split("\n"), r.source.split("\n")
    assert len(before) == len(after)
    changed = {i + 1 for i, (a, b) in enumerate(zip(before, after)) if a != b}
    assert changed == {5, 7, 8, 9}


def test_script_and_comment_content_is_never_edited():
    head = '<script>if (a<b && c) { x="</p>" }</script><!-- a & b < c -->'
    r = fix(head + "<p>t")
    assert r.source == head + "<p>t</p>"


FRAGMENTS = [
    "<div>", "</div>", "<p>", "</p>", "<br>", "</br>", '<a href="x">', '<a href="x>',
    "<img alt='y", "</", "<", "&", "&amp;", "<!--", "-->", "<!x>", "<script>",
    "</script>", "text ", "\n", "=", '"', "/", ">", "<p id=a>",
    "<p id=a class=b class=c>", "<!DOCTYPE html>", "<!DOCTYPE x>",
]


def test_fuzz_terminates_and_cleans():
    rnd = random.Random(7)
    for _ in range(1500):
        src = "".join(rnd.choice(FRAGMENTS) for _ in range(rnd.randint(1, 25)))
        r = fix(src)
        assert r.passes < 50, src
        assert {e.kind for e in r.remaining} <= {"syntax-error"}, (src, r.source, r.remaining)


# ---------------------------------------------------------------- review cases


def tree_shape(node):
    return shape(node)


@pytest.mark.parametrize("src, expected", [
    ('<ul>\n  <li class="a"\n</ul>\n', '<ul>\n  <li class="a"></li>\n</ul>\n'),
    ("<div><p\n</div>", "<div><p></p>\n</div>"),
    ("<div><p x\n</div>", "<div><p x></p>\n</div>"),
    ("<p>a<br\n<b>x</b></p>", "<p>a<br>\n<b>x</b></p>"),
])
def test_missing_gt_before_another_tag(src, expected):
    r = fix(src)
    assert r.source == expected
    assert r.remaining == []


def test_void_element_missing_gt_is_one_edit():
    r = fix("<p>a<br\n<b>x</b></p>")
    assert labels(r) == [("missing-gt", "safe")]


@pytest.mark.parametrize("src, expected", [
    ("<br//x>", "<br  x>"),
    ("<a b//c>t</a>", "<a b  c>t</a>"),
])
def test_stray_characters_never_glue_two_names(src, expected):
    assert fix(src).source == expected


@pytest.mark.parametrize("src", ["<br//x>", "<a b//c>t</a>", "<br/=c>", '<a b"c>t</a>'])
def test_stray_character_fixes_keep_the_tree(src):
    r = fix(src)
    assert r.remaining == []
    assert tree_shape(check(src)[0]) == tree_shape(check(r.source)[0]), r.source


@pytest.mark.parametrize("src, kept", [
    ("<p>if a </ 5 and b > 3 then</p>", " 5 and b "),
    ("<p>x </ b then c > d</p>", " b then c "),
])
def test_end_tag_without_a_name_keeps_the_text(src, kept):
    r = fix(src)
    assert kept in r.source and r.remaining == []
    assert all(f.confidence == "guess" for f in r.fixes)


def test_empty_end_tag_is_still_removed():
    assert fix("<p>a</>b</p>").source == "<p>ab</p>"


@pytest.mark.parametrize("src, expected", [
    ('<a title="a > b"class="c">t</a>', '<a title="a > b" class="c">t</a>'),
    ("<a onclick=\"if (a > b) go('x')\"id=\"k\">t</a>",
     "<a onclick=\"if (a > b) go('x')\" id=\"k\">t</a>"),
])
def test_gt_in_a_closed_value_is_kept_when_the_tag_has_another_fault(src, expected):
    assert fix(src).source == expected


def test_positions_are_original_after_several_passes():
    r = fix('<img alt="x>\n<p>a</p>\n<br></br>\n')
    assert r.passes >= 2
    assert [(f.line, f.col, f.kind) for f in r.fixes] == [
        (1, 10, "unterminated-attr-value"), (3, 5, "void-end-tag")]


def test_many_unclosed_quotes_are_all_fixed():
    src = "".join(f'<img alt="x{i}>\n' for i in range(60))
    r = fix(src)
    assert r.remaining == []
    assert r.source == "".join(f'<img alt="x{i}">\n' for i in range(60))
