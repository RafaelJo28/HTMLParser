"""DFA-based lexer for the HTML subset used by the HTML Parser and Checker.

The lexer turns raw characters into the 13 token types of Table 1 in a single
left-to-right pass. It is an explicit state machine with 17 states, based on
the tokenizer states in the WHATWG HTML Living Standard.

Token interface (shared with the parser and tree builder)
---------------------------------------------------------
    Token(type, value, line, col)

    TAG_OPEN    value = lowercase tag name       (non-void start tag)
    VOID_OPEN   value = lowercase tag name       (area, base, br, col, ...)
    ATTR_NAME   value = lowercase attribute name
    EQ          value = "="
    ATTR_VALUE  value = contents WITHOUT the surrounding quotes
    TAG_END     value = ">"
    SELF_CLOSE  value = "/>"
    END_TAG     value = lowercase tag name
    TEXT        value = raw text (character references are NOT decoded)
    RAWTEXT     value = raw contents of <script> / <style>
    COMMENT     value = comment contents without <!-- and -->
    DOCTYPE     value = text between "<!DOCTYPE" and ">", stripped
    EOF         value = ""

Conventions
-----------
* line and col are 1-based. A line break is "\\n" only, so "\\r\\n" counts as
  one break. col counts characters (code points); a tab is one column.
* A token's position is where it starts. For ATTR_VALUE that is the opening
  quote, for END_TAG / COMMENT / DOCTYPE it is the "<".
* The token list always ends with exactly one EOF token.
* The lexer never raises on bad input. It records a LexError, recovers and
  keeps going, so one mistake does not hide the rest.

Extension over Table 1: CHARREF also accepts hexadecimal references such as
&#x27; because real pages use them constantly.

Run as a script to dump the tokens of a file:  python lexer.py page.html
"""

from __future__ import annotations

import bisect
import re
import string
import sys
from dataclasses import dataclass
from enum import Enum, auto


class TokenType(Enum):
    DOCTYPE = auto()
    TEXT = auto()
    RAWTEXT = auto()
    COMMENT = auto()
    TAG_OPEN = auto()
    VOID_OPEN = auto()
    ATTR_NAME = auto()
    EQ = auto()
    ATTR_VALUE = auto()
    TAG_END = auto()
    SELF_CLOSE = auto()
    END_TAG = auto()
    EOF = auto()


@dataclass(frozen=True, slots=True)
class Token:
    type: TokenType
    value: str
    line: int
    col: int

    def __str__(self) -> str:
        return f"{self.type.name:<10} {self.value!r:<28} {self.line}:{self.col}"


@dataclass(frozen=True, slots=True)
class LexError:
    line: int
    col: int
    kind: str
    message: str

    def __str__(self) -> str:
        return f"{self.line}:{self.col}: [{self.kind}] {self.message}"


class State(Enum):
    """The 17 states of the DFA."""

    DATA = auto()
    TAG_OPEN = auto()
    TAG_NAME = auto()
    BEFORE_ATTR_NAME = auto()
    ATTR_NAME = auto()
    AFTER_ATTR_NAME = auto()
    BEFORE_ATTR_VALUE = auto()
    ATTR_VALUE_DQ = auto()
    ATTR_VALUE_SQ = auto()
    ATTR_VALUE_UQ = auto()
    SELF_CLOSING = auto()
    END_TAG_OPEN = auto()
    END_TAG_NAME = auto()
    MARKUP_DECL = auto()
    COMMENT = auto()
    DOCTYPE = auto()
    RAWTEXT = auto()


VOID_ELEMENTS = frozenset(
    "area base br col embed hr img input link meta source track wbr".split()
)
RAW_TEXT_ELEMENTS = frozenset({"script", "style"})

_WS = frozenset(" \t\n\r\f")
_LETTERS = frozenset(string.ascii_letters)
_TAG_NAME_STOP = frozenset(" \t\n\r\f/>")
_ATTR_NAME_STOP = frozenset(" \t\n\r\f\"'>/=")
_UNQUOTED_STOP = frozenset(" \t\n\r\f\"'=<>")

_CHARREF = re.compile(r"&(?:[A-Za-z][A-Za-z0-9-]*|#[0-9]+|#[xX][0-9A-Fa-f]+);")
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9-]*")
_RAW_END = {
    name: re.compile(r"</" + name + r"(?=[ \t\n\r\f/>])", re.IGNORECASE)
    for name in RAW_TEXT_ELEMENTS
}


class Lexer:
    def __init__(self, source: str) -> None:
        self.s = source
        self.n = len(source)
        self.tokens: list[Token] = []
        self.errors: list[LexError] = []
        # Start index of every line, so positions are computed on demand.
        self._line_starts = [0] + [m.end() for m in re.finditer("\n", source)]

    # -- helpers -----------------------------------------------------------

    def _pos(self, idx: int) -> tuple[int, int]:
        line = bisect.bisect_right(self._line_starts, idx)
        return line, idx - self._line_starts[line - 1] + 1

    def _emit(self, type_: TokenType, value: str, idx: int) -> None:
        line, col = self._pos(idx)
        self.tokens.append(Token(type_, value, line, col))

    def _error(self, idx: int, kind: str, message: str) -> None:
        line, col = self._pos(idx)
        self.errors.append(LexError(line, col, kind, message))

    # -- the DFA -----------------------------------------------------------

    def run(self) -> tuple[list[Token], list[LexError]]:
        s, n = self.s, self.n
        T = TokenType
        i = 0
        state = State.DATA
        tok_start = 0  # index of the "<" of the markup being lexed
        mark = 0  # start index of the name / value being scanned
        pending_raw: str | None = None  # set by <script> / <style> start tags
        raw_name = ""

        while True:
            if state is State.DATA:
                start = i
                while i < n:
                    c = s[i]
                    if c == "<":
                        nxt = s[i + 1] if i + 1 < n else ""
                        if nxt in _LETTERS or nxt == "/" or nxt == "!":
                            break
                        self._error(
                            i, "stray-lt", "'<' does not start a tag; treated as text"
                        )
                    elif c == "&":
                        m = _CHARREF.match(s, i)
                        if m:
                            i = m.end()
                            continue
                        self._error(
                            i,
                            "bad-charref",
                            "'&' is not a valid character reference; treated as text",
                        )
                    i += 1
                if i > start:
                    self._emit(T.TEXT, s[start:i], start)
                if i >= n:
                    self._emit(T.EOF, "", n)
                    break
                tok_start = i
                i += 1
                state = State.TAG_OPEN

            elif state is State.TAG_OPEN:
                # DATA guarantees a character follows "<".
                c = s[i]
                if c == "/":
                    i += 1
                    state = State.END_TAG_OPEN
                elif c == "!":
                    i += 1
                    state = State.MARKUP_DECL
                else:
                    mark = i
                    state = State.TAG_NAME

            elif state is State.TAG_NAME:
                while i < n and s[i] not in _TAG_NAME_STOP:
                    i += 1
                name = s[mark:i].lower()
                if not _NAME.fullmatch(name):
                    self._error(
                        mark, "bad-tag-name", f"invalid character in tag name {name!r}"
                    )
                if name in VOID_ELEMENTS:
                    self._emit(T.VOID_OPEN, name, tok_start)
                else:
                    self._emit(T.TAG_OPEN, name, tok_start)
                pending_raw = name if name in RAW_TEXT_ELEMENTS else None
                state = State.BEFORE_ATTR_NAME

            elif state is State.BEFORE_ATTR_NAME:
                while i < n and s[i] in _WS:
                    i += 1
                if i >= n:
                    self._error(tok_start, "eof-in-tag", "end of file inside a tag")
                    self._emit(T.EOF, "", n)
                    break
                c = s[i]
                if c == ">":
                    self._emit(T.TAG_END, ">", i)
                    i += 1
                    if pending_raw is not None:
                        raw_name, pending_raw, state = pending_raw, None, State.RAWTEXT
                    else:
                        state = State.DATA
                elif c == "/":
                    state = State.SELF_CLOSING
                elif c == "<":
                    self._error(
                        i,
                        "missing-gt",
                        "'<' inside a tag; the tag was never closed with '>'",
                    )
                    pending_raw = None
                    state = State.DATA
                elif c in "=\"'":
                    self._error(
                        i,
                        "bad-attr-name",
                        f"unexpected {c!r} where an attribute name was expected; skipped",
                    )
                    i += 1
                else:
                    mark = i
                    state = State.ATTR_NAME

            elif state is State.ATTR_NAME:
                while i < n and s[i] not in _ATTR_NAME_STOP:
                    i += 1
                self._emit(T.ATTR_NAME, s[mark:i].lower(), mark)
                state = State.AFTER_ATTR_NAME

            elif state is State.AFTER_ATTR_NAME:
                while i < n and s[i] in _WS:
                    i += 1
                if i < n and s[i] == "=":
                    self._emit(T.EQ, "=", i)
                    i += 1
                    state = State.BEFORE_ATTR_VALUE
                else:
                    state = State.BEFORE_ATTR_NAME  # handles >, /, EOF, next attr

            elif state is State.BEFORE_ATTR_VALUE:
                while i < n and s[i] in _WS:
                    i += 1
                if i >= n:
                    self._error(tok_start, "eof-in-tag", "end of file inside a tag")
                    self._emit(T.EOF, "", n)
                    break
                c = s[i]
                if c == '"':
                    mark = i
                    i += 1
                    state = State.ATTR_VALUE_DQ
                elif c == "'":
                    mark = i
                    i += 1
                    state = State.ATTR_VALUE_SQ
                elif c == ">":
                    self._error(
                        i,
                        "missing-attr-value",
                        "'=' must be followed by an attribute value",
                    )
                    state = State.BEFORE_ATTR_NAME
                else:
                    mark = i
                    if c in "=<":
                        self._error(
                            i,
                            "bad-attr-value",
                            f"unexpected {c!r} at the start of an unquoted attribute value",
                        )
                        i += 1
                    state = State.ATTR_VALUE_UQ

            elif state is State.ATTR_VALUE_DQ or state is State.ATTR_VALUE_SQ:
                quote = '"' if state is State.ATTR_VALUE_DQ else "'"
                j = s.find(quote, i)
                if j == -1:
                    self._error(
                        mark,
                        "unterminated-attr-value",
                        f"attribute value opened with {quote} is never closed",
                    )
                    self._emit(T.ATTR_VALUE, s[i:], mark)
                    self._emit(T.EOF, "", n)
                    break
                self._emit(T.ATTR_VALUE, s[i:j], mark)
                i = j + 1
                if i < n and s[i] not in _WS and s[i] not in "/>":
                    self._error(
                        i, "missing-space", "no whitespace between attributes"
                    )
                state = State.BEFORE_ATTR_NAME

            elif state is State.ATTR_VALUE_UQ:
                while i < n and s[i] not in _UNQUOTED_STOP:
                    i += 1
                self._emit(T.ATTR_VALUE, s[mark:i], mark)
                state = State.BEFORE_ATTR_NAME

            elif state is State.SELF_CLOSING:
                if s.startswith("/>", i):
                    self._emit(T.SELF_CLOSE, "/>", i)
                    i += 2
                    pending_raw = None  # <script/> is an empty element
                    state = State.DATA
                else:
                    self._error(i, "stray-slash", "'/' in a tag is not followed by '>'")
                    i += 1
                    state = State.BEFORE_ATTR_NAME

            elif state is State.END_TAG_OPEN:
                if i < n and s[i] in _LETTERS:
                    mark = i
                    state = State.END_TAG_NAME
                else:
                    self._error(
                        tok_start, "bad-end-tag", "'</' must be followed by a tag name"
                    )
                    j = s.find(">", i)
                    i = n if j == -1 else j + 1
                    state = State.DATA

            elif state is State.END_TAG_NAME:
                while i < n and s[i] not in _TAG_NAME_STOP:
                    i += 1
                name = s[mark:i].lower()
                if not _NAME.fullmatch(name):
                    self._error(
                        mark, "bad-tag-name", f"invalid character in tag name {name!r}"
                    )
                while i < n and s[i] in _WS:
                    i += 1
                if i < n and s[i] == ">":
                    i += 1
                else:
                    self._error(
                        tok_start,
                        "bad-end-tag",
                        f"end tag </{name}> has unexpected content or is not closed by '>'",
                    )
                    j = s.find(">", i)
                    i = n if j == -1 else j + 1
                self._emit(T.END_TAG, name, tok_start)
                state = State.DATA

            elif state is State.MARKUP_DECL:
                if s.startswith("--", i):
                    i += 2
                    mark = i
                    state = State.COMMENT
                elif s[i : i + 7].lower() == "doctype":
                    i += 7
                    mark = i
                    state = State.DOCTYPE
                else:
                    self._error(
                        tok_start,
                        "bogus-declaration",
                        "'<!' must start a comment or a DOCTYPE; treated as a comment",
                    )
                    j = s.find(">", i)
                    end = n if j == -1 else j
                    self._emit(T.COMMENT, s[i:end], tok_start)
                    i = n if j == -1 else j + 1
                    state = State.DATA

            elif state is State.COMMENT:
                j = s.find("-->", mark)
                if j == -1:
                    self._error(tok_start, "eof-in-comment", "comment is never closed")
                    self._emit(T.COMMENT, s[mark:], tok_start)
                    i = n
                else:
                    body = s[mark:j]
                    if "--" in body:
                        self._error(
                            tok_start, "bad-comment", "'--' is not allowed inside a comment"
                        )
                    self._emit(T.COMMENT, body, tok_start)
                    i = j + 3
                state = State.DATA

            elif state is State.DOCTYPE:
                j = s.find(">", mark)
                if j == -1:
                    self._error(tok_start, "eof-in-doctype", "DOCTYPE is never closed")
                    body = s[mark:]
                    i = n
                else:
                    body = s[mark:j]
                    i = j + 1
                if not (body[:1] in _WS and body.strip().lower() == "html"):
                    self._error(
                        tok_start,
                        "bad-doctype",
                        "only <!DOCTYPE html> is supported",
                    )
                self._emit(T.DOCTYPE, body.strip(), tok_start)
                state = State.DATA

            elif state is State.RAWTEXT:
                m = _RAW_END[raw_name].search(s, i)
                end = m.start() if m else n
                if m is None:
                    self._error(
                        i,
                        "eof-in-rawtext",
                        f"<{raw_name}> is never closed",
                    )
                if end > i:
                    self._emit(T.RAWTEXT, s[i:end], i)
                i = end
                state = State.DATA

            else:  # pragma: no cover - every State is handled above
                raise AssertionError(f"unhandled state {state}")

        return self.tokens, self.errors


def tokenize(source: str) -> tuple[list[Token], list[LexError]]:
    """Lex `source` and return (tokens, errors). Tokens always end with EOF."""
    return Lexer(source).run()


def _main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python lexer.py <file.html>", file=sys.stderr)
        return 2
    with open(argv[1], encoding="utf-8") as fh:
        source = fh.read()
    tokens, errors = tokenize(source)
    for tok in tokens:
        print(tok)
    if errors:
        print(f"\n{len(errors)} lexer error(s):")
        for err in errors:
            print(f"  {err}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
