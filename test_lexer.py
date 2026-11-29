import random

import pytest

from lexer import VOID_ELEMENTS, TokenType, tokenize

EOF = ("EOF", "")


def lex(src):
    tokens, errors = tokenize(src)
    return [(t.type.name, t.value) for t in tokens], errors


def kinds(errors):
    return [e.kind for e in errors]


def of_type(tokens, type_):
    return [t for t in tokens if t.type is type_]


# ---------------------------------------------------------------- basics


def test_empty_input_is_just_eof():
    tokens, errors = tokenize("")
    assert [(t.type, t.line, t.col) for t in tokens] == [(TokenType.EOF, 1, 1)]
    assert errors == []


def test_simple_element():
    assert lex("<p>hi</p>") == (
        [("TAG_OPEN", "p"), ("TAG_END", ">"), ("TEXT", "hi"), ("END_TAG", "p"), EOF],
        [],
    )


def test_plain_text_only():
    assert lex("hello world") == ([("TEXT", "hello world"), EOF], [])


def test_nested_elements():
    toks, errors = lex("<div><span>x</span></div>")
    assert [t for t, _ in toks] == [
        "TAG_OPEN", "TAG_END", "TAG_OPEN", "TAG_END", "TEXT",
        "END_TAG", "END_TAG", "EOF",
    ]
    assert errors == []


def test_tag_names_are_lowercased():
    toks, _ = lex("<DIV></Div>")
    assert ("TAG_OPEN", "div") in toks
    assert ("END_TAG", "div") in toks


def test_tag_name_with_digit_and_dash():
    toks, errors = lex("<h1></h1><my-tag></my-tag>")
    assert ("TAG_OPEN", "h1") in toks and ("TAG_OPEN", "my-tag") in toks
    assert errors == []


# --------------------------------------------------------------- doctype


@pytest.mark.parametrize("src", ["<!DOCTYPE html>", "<!doctype HTML>", "<!DOCTYPE  html >"])
def test_valid_doctype(src):
    assert lex(src) == ([("DOCTYPE", src[9:-1].strip()), EOF], [])


@pytest.mark.parametrize(
    "src", ['<!DOCTYPE html PUBLIC "x">', "<!DOCTYPEhtml>", "<!DOCTYPE>"]
)
def test_unsupported_doctype_is_reported(src):
    toks, errors = lex(src)
    assert toks[0][0] == "DOCTYPE"
    assert kinds(errors) == ["bad-doctype"]


def test_unterminated_doctype():
    toks, errors = lex("<!DOCTYPE html")
    assert toks[-1] == EOF
    assert "eof-in-doctype" in kinds(errors)


# ------------------------------------------------------- void / self-close


@pytest.mark.parametrize("name", sorted(VOID_ELEMENTS))
def test_every_void_element_is_void_open(name):
    toks, errors = lex(f"<{name}>")
    assert toks == [("VOID_OPEN", name), ("TAG_END", ">"), EOF]
    assert errors == []


def test_void_classification_is_case_insensitive():
    assert lex("<BR>")[0][0] == ("VOID_OPEN", "br")


def test_void_with_self_close_and_attributes():
    toks, errors = lex('<img src="a.png" alt="x"/>')
    assert toks == [
        ("VOID_OPEN", "img"),
        ("ATTR_NAME", "src"), ("EQ", "="), ("ATTR_VALUE", "a.png"),
        ("ATTR_NAME", "alt"), ("EQ", "="), ("ATTR_VALUE", "x"),
        ("SELF_CLOSE", "/>"),
        EOF,
    ]
    assert errors == []


def test_non_void_self_close():
    assert lex("<div/>") == ([("TAG_OPEN", "div"), ("SELF_CLOSE", "/>"), EOF], [])


def test_void_end_tag_is_still_lexed_as_end_tag():
    # Reporting </br> is the tree builder's job, not the lexer's.
    assert ("END_TAG", "br") in lex("</br>")[0]


# ------------------------------------------------------------ attributes


def test_attribute_forms():
    toks, errors = lex("<a href=\"x\" id='y' data-n=5 disabled>")
    assert toks == [
        ("TAG_OPEN", "a"),
        ("ATTR_NAME", "href"), ("EQ", "="), ("ATTR_VALUE", "x"),
        ("ATTR_NAME", "id"), ("EQ", "="), ("ATTR_VALUE", "y"),
        ("ATTR_NAME", "data-n"), ("EQ", "="), ("ATTR_VALUE", "5"),
        ("ATTR_NAME", "disabled"),
        ("TAG_END", ">"),
        EOF,
    ]
    assert errors == []


def test_whitespace_around_equals():
    toks, errors = lex('<a  href = "x" >')
    assert toks == [
        ("TAG_OPEN", "a"), ("ATTR_NAME", "href"), ("EQ", "="),
        ("ATTR_VALUE", "x"), ("TAG_END", ">"), EOF,
    ]
    assert errors == []


def test_attribute_names_are_lowercased():
    assert ("ATTR_NAME", "class") in lex('<p CLASS="a">')[0]


def test_unquoted_value_may_contain_slash():
    toks, _ = lex("<a href=/x/y>")
    assert ("ATTR_VALUE", "/x/y") in toks
    assert ("TAG_END", ">") in toks


def test_quoted_value_may_contain_markup_chars_and_other_quote():
    toks, errors = lex("""<a title="it's <b> & 'ok'" alt='say "hi"'>""")
    assert ("ATTR_VALUE", "it's <b> & 'ok'") in toks
    assert ("ATTR_VALUE", 'say "hi"') in toks
    assert errors == []


def test_empty_quoted_value():
    assert ("ATTR_VALUE", "") in lex('<a href="">')[0]


def test_multiline_tag():
    toks, errors = lex('<div\n  class="a"\n  id="b"\n>')
    assert [t for t, _ in toks] == [
        "TAG_OPEN", "ATTR_NAME", "EQ", "ATTR_VALUE",
        "ATTR_NAME", "EQ", "ATTR_VALUE", "TAG_END", "EOF",
    ]
    assert errors == []


# -------------------------------------------------------------- comments


def test_comment():
    assert lex("<!-- hi -->") == ([("COMMENT", " hi "), EOF], [])


def test_comment_hides_markup():
    toks, errors = lex("<!-- <div> </p> -->")
    assert toks == [("COMMENT", " <div> </p> "), EOF]
    assert errors == []


def test_empty_comment():
    assert lex("<!---->") == ([("COMMENT", ""), EOF], [])


def test_unterminated_comment():
    toks, errors = lex("<!-- never closed")
    assert toks == [("COMMENT", " never closed"), EOF]
    assert kinds(errors) == ["eof-in-comment"]


def test_double_dash_inside_comment_is_reported():
    toks, errors = lex("<!-- a -- b -->")
    assert toks[0] == ("COMMENT", " a -- b ")
    assert kinds(errors) == ["bad-comment"]


def test_bogus_declaration_becomes_comment():
    toks, errors = lex("<!ELEMENT x>")
    assert toks == [("COMMENT", "ELEMENT x"), EOF]
    assert kinds(errors) == ["bogus-declaration"]


# --------------------------------------------------------------- rawtext


def test_script_contents_are_one_rawtext_token():
    src = '<script>if (a < b) { x = "</div>"; }</script>'
    assert lex(src) == (
        [
            ("TAG_OPEN", "script"), ("TAG_END", ">"),
            ("RAWTEXT", 'if (a < b) { x = "</div>"; }'),
            ("END_TAG", "script"), EOF,
        ],
        [],
    )


def test_style_contents_are_rawtext():
    toks, errors = lex("<style>a>b{}</style>")
    assert ("RAWTEXT", "a>b{}") in toks
    assert errors == []


def test_rawtext_end_tag_is_case_insensitive():
    toks, errors = lex("<script>x</SCRIPT>")
    assert toks == [
        ("TAG_OPEN", "script"), ("TAG_END", ">"), ("RAWTEXT", "x"),
        ("END_TAG", "script"), EOF,
    ]
    assert errors == []


def test_end_tag_with_longer_name_does_not_close_script():
    toks, _ = lex("<script>a</scripty>b</script>")
    assert ("RAWTEXT", "a</scripty>b") in toks


def test_end_tag_with_trailing_space_closes_script():
    toks, errors = lex("<script>a</script >")
    assert ("END_TAG", "script") in toks
    assert errors == []


def test_empty_script_has_no_rawtext_token():
    toks, _ = lex("<script></script>")
    assert [t for t, _ in toks] == ["TAG_OPEN", "TAG_END", "END_TAG", "EOF"]


def test_script_with_attributes_enters_rawtext():
    toks, _ = lex('<script src="a.js">x<y</script>')
    assert ("RAWTEXT", "x<y") in toks


def test_self_closed_script_is_not_rawtext():
    toks, errors = lex("<script/>text<b>")
    assert toks[:3] == [("TAG_OPEN", "script"), ("SELF_CLOSE", "/>"), ("TEXT", "text")]
    assert ("TAG_OPEN", "b") in toks
    assert errors == []


def test_unterminated_script():
    toks, errors = lex("<script>var x;")
    assert toks == [
        ("TAG_OPEN", "script"), ("TAG_END", ">"), ("RAWTEXT", "var x;"), EOF
    ]
    assert kinds(errors) == ["eof-in-rawtext"]


def test_comment_inside_script_is_not_a_comment_token():
    toks, _ = lex("<script><!-- x --></script>")
    assert ("RAWTEXT", "<!-- x -->") in toks
    assert not of_type(tokenize("<script><!-- x --></script>")[0], TokenType.COMMENT)


# ------------------------------------------------------ character refs


def test_valid_character_references_stay_in_text():
    src = "a &amp; b &#65; &#x41; &nbsp;"
    assert lex(src) == ([("TEXT", src), EOF], [])


@pytest.mark.parametrize("src", ["AT&T", "&amp", "a & b", "&#;", "&#xZZ;"])
def test_bad_character_reference_is_reported_but_kept(src):
    toks, errors = lex(src)
    assert toks == [("TEXT", src), EOF]
    assert "bad-charref" in kinds(errors)


# ------------------------------------------------------------ stray '<'


@pytest.mark.parametrize("src", ["a < b", "1<2", "x <", "a <3"])
def test_stray_lt_is_text(src):
    toks, errors = lex(src)
    assert toks == [("TEXT", src), EOF]
    assert kinds(errors) == ["stray-lt"]


# ------------------------------------------------------------- positions


def test_positions_across_lines():
    tokens, _ = tokenize("<div>\n  <p>x</p>\n</div>")
    by = lambda ty, v: next(t for t in tokens if t.type is ty and t.value == v)
    assert (by(TokenType.TAG_OPEN, "div").line, by(TokenType.TAG_OPEN, "div").col) == (1, 1)
    assert (by(TokenType.TAG_END, ">").line, by(TokenType.TAG_END, ">").col) == (1, 5)
    p = by(TokenType.TAG_OPEN, "p")
    assert (p.line, p.col) == (2, 3)
    end_p = by(TokenType.END_TAG, "p")
    assert (end_p.line, end_p.col) == (2, 7)
    end_div = by(TokenType.END_TAG, "div")
    assert (end_div.line, end_div.col) == (3, 1)
    assert (tokens[-1].line, tokens[-1].col) == (3, 7)


def test_crlf_counts_as_one_line_break():
    tokens, _ = tokenize("a\r\n<b>")
    b = next(t for t in tokens if t.type is TokenType.TAG_OPEN)
    assert (b.line, b.col) == (2, 1)


def test_tab_is_one_column():
    tokens, _ = tokenize("\t<b>")
    assert (tokens[1].line, tokens[1].col) == (1, 2)


def test_attribute_value_position_is_opening_quote():
    tokens, _ = tokenize('<a href="x">')
    v = next(t for t in tokens if t.type is TokenType.ATTR_VALUE)
    assert (v.line, v.col) == (1, 9)


def test_positions_count_unicode_code_points():
    tokens, _ = tokenize("héllo <b>")
    b = next(t for t in tokens if t.type is TokenType.TAG_OPEN)
    assert (b.line, b.col) == (1, 7)


def test_error_positions():
    _, errors = tokenize("<p>\n  a < b\n</p>")
    assert [(e.line, e.col) for e in errors] == [(2, 5)]


# ------------------------------------------------------ malformed input


def test_eof_inside_tag():
    toks, errors = lex('<div class="a"')
    assert toks[-1] == EOF
    assert kinds(errors) == ["eof-in-tag"]
    assert (errors[0].line, errors[0].col) == (1, 1)


def test_eof_right_after_lt():
    toks, errors = lex("<")
    assert toks == [("TEXT", "<"), EOF]
    assert kinds(errors) == ["stray-lt"]


def test_unterminated_attribute_value():
    toks, errors = lex('<a href="x>')
    assert ("ATTR_VALUE", "x>") in toks
    assert kinds(errors) == ["unterminated-attr-value"]
    assert toks[-1] == EOF


def test_missing_gt_before_next_tag():
    toks, errors = lex("<div <p>")
    assert toks == [
        ("TAG_OPEN", "div"), ("TAG_OPEN", "p"), ("TAG_END", ">"), EOF
    ]
    assert kinds(errors) == ["missing-gt"]


def test_end_tag_without_name():
    toks, errors = lex("a</ div>b")
    assert toks == [("TEXT", "a"), ("TEXT", "b"), EOF]
    assert kinds(errors) == ["bad-end-tag"]


def test_end_tag_with_junk_still_emits_end_tag():
    toks, errors = lex("</div foo>")
    assert toks == [("END_TAG", "div"), EOF]
    assert kinds(errors) == ["bad-end-tag"]


def test_unterminated_end_tag():
    toks, errors = lex("</div")
    assert toks == [("END_TAG", "div"), EOF]
    assert kinds(errors) == ["bad-end-tag"]


def test_missing_space_between_attributes():
    toks, errors = lex('<a b="1"c="2">')
    assert [t for t in toks if t[0] == "ATTR_NAME"] == [
        ("ATTR_NAME", "b"), ("ATTR_NAME", "c")
    ]
    assert kinds(errors) == ["missing-space"]


def test_equals_without_value():
    toks, errors = lex("<a href=>")
    assert toks == [
        ("TAG_OPEN", "a"), ("ATTR_NAME", "href"), ("EQ", "="), ("TAG_END", ">"), EOF
    ]
    assert kinds(errors) == ["missing-attr-value"]


def test_stray_slash_inside_tag():
    toks, errors = lex("<a / b>")
    assert ("ATTR_NAME", "b") in toks
    assert kinds(errors) == ["stray-slash"]


def test_quote_where_attribute_name_expected():
    toks, errors = lex('<a "x">')
    assert kinds(errors).count("bad-attr-name") >= 1
    assert toks[-1] == EOF


def test_one_error_does_not_hide_the_next():
    toks, errors = lex("a < b &x <!-- open")
    assert kinds(errors) == ["stray-lt", "bad-charref", "eof-in-comment"]


# ------------------------------------------------- invariants and fuzzing

PIECES = [
    "<", ">", "/", "=", "!", "-", '"', "'", " ", "\n", "&", ";", "#",
    "div", "script", "style", "a", "br", "!--", "-->", "</", "<!DOCTYPE", "x=",
]


@pytest.mark.parametrize("seed", range(5))
def test_fuzz_always_terminates_with_well_formed_stream(seed):
    rng = random.Random(seed)
    for _ in range(600):
        src = "".join(rng.choice(PIECES) for _ in range(rng.randint(0, 25)))
        tokens, errors = tokenize(src)
        assert tokens[-1].type is TokenType.EOF, src
        assert sum(t.type is TokenType.EOF for t in tokens) == 1, src
        positions = [(t.line, t.col) for t in tokens]
        assert positions == sorted(positions), src
        assert all(line >= 1 and col >= 1 for line, col in positions), src
        assert all(e.line >= 1 and e.col >= 1 for e in errors), src


def test_well_formed_input_has_no_errors():
    src = (
        "<!DOCTYPE html>\n<html lang=\"en\">\n<head><meta charset=\"utf-8\">"
        "<title>T &amp; U</title><style>p>a{}</style></head>\n"
        "<body><!-- c --><p class='x'>hi<br/></p>"
        "<script>if (1 < 2) {}</script></body>\n</html>\n"
    )
    _, errors = tokenize(src)
    assert errors == []


def test_large_input_token_count():
    chunk = '<div class="a"><p>text &amp; more</p><br></div>\n'
    reps = 20_000
    tokens, errors = tokenize(chunk * reps)
    per_chunk = 6 + 2 + 3 + 1  # div(open,attr,eq,val,end)+p... counted below
    expected = reps * (
        5      # <div class="a">  : TAG_OPEN ATTR_NAME EQ ATTR_VALUE TAG_END
        + 4    # <p>text &amp; more</p> : TAG_OPEN TAG_END TEXT END_TAG
        + 2    # <br> : VOID_OPEN TAG_END
        + 1    # </div>
        + 1    # "\n" TEXT
    ) + 1      # EOF
    assert errors == []
    assert len(tokens) == expected
