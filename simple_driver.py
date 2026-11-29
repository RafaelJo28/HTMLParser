"""Temporary stand-in driver for the LL(1) parser.

A plain loop over tokens that feeds a TreeBuilder. To be replaced by the
LL(1) parser when it is ready.
"""

from __future__ import annotations

from lexer import TokenType, tokenize

from tree import Attr, CheckError, Node, TreeBuilder

DOCTYPE = TokenType.DOCTYPE
END_TAG = TokenType.END_TAG
EOF = TokenType.EOF
RAWTEXT = TokenType.RAWTEXT
SELF_CLOSE = TokenType.SELF_CLOSE
TAG_END = TokenType.TAG_END
TAG_OPEN = TokenType.TAG_OPEN
TEXT = TokenType.TEXT
VOID_OPEN = TokenType.VOID_OPEN
ATTR_NAME = TokenType.ATTR_NAME
ATTR_VALUE = TokenType.ATTR_VALUE
COMMENT = TokenType.COMMENT
EQ = TokenType.EQ


def check(source: str) -> tuple[Node, list[CheckError]]:
    """Lex `source`, build the tree, and return (document, errors)."""
    tokens, lex_errors = tokenize(source)
    builder = TreeBuilder()
    i = 0
    n = len(tokens)

    while i < n:
        tok = tokens[i]

        if tok.type is DOCTYPE:
            builder.on_doctype(tok.value, tok.line, tok.col)
            i += 1
        elif tok.type is TEXT:
            builder.on_text(tok.value, tok.line, tok.col)
            i += 1
        elif tok.type is RAWTEXT:
            builder.on_rawtext(tok.value, tok.line, tok.col)
            i += 1
        elif tok.type is COMMENT:
            builder.on_comment(tok.value, tok.line, tok.col)
            i += 1
        elif tok.type is END_TAG:
            builder.on_end(tok.value, tok.line, tok.col)
            i += 1
        elif tok.type is EOF:
            document, errors = builder.finish(tok.line, tok.col)
            i += 1
        elif tok.type in (TAG_OPEN, VOID_OPEN):
            name = tok.value
            start_line, start_col = tok.line, tok.col
            i += 1
            attrs: list[Attr] = []
            # Collect attributes.
            while i < n:
                a_tok = tokens[i]
                if a_tok.type is ATTR_NAME:
                    attr_name = a_tok.value
                    attr_line, attr_col = a_tok.line, a_tok.col
                    i += 1
                    value: str | None = None
                    if i < n and tokens[i].type is EQ:
                        i += 1
                        if i < n and tokens[i].type is ATTR_VALUE:
                            value = tokens[i].value
                            i += 1
                    attrs.append(Attr(attr_name, value, attr_line, attr_col))
                elif a_tok.type in (TAG_END, SELF_CLOSE):
                    leaf = (tok.type is VOID_OPEN) or (a_tok.type is SELF_CLOSE)
                    builder.on_open(
                        name, attrs, start_line, start_col, leaf=leaf
                    )
                    i += 1
                    break
                else:
                    # Any other token ends the tag without consuming it.
                    leaf = False
                    builder.on_open(name, attrs, start_line, start_col, leaf=leaf)
                    break
        else:
            # Unknown token type: skip it.
            i += 1

    # Merge lexer errors with builder errors, sorted by (line, col), stable.
    merged = [
        CheckError(e.line, e.col, e.kind, e.message) for e in lex_errors
    ] + errors
    merged.sort(key=lambda e: (e.line, e.col))
    return document, merged
