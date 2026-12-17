"""Fixer for the HTML Parser and Checker: diagnostics turned into text edits.

The checker already assumes a repair for every error so that it can keep
going, but that repair only exists in its tree. fix() writes the repairs back:
each diagnostic becomes one small edit on the source text, the edits are
applied, and the checker runs again. This repeats until no errors are left.

    result = fix(source)
    result.source     corrected text
    result.fixes      what was changed, with positions in the ORIGINAL text
    result.remaining  errors still there at the end (normally empty)

Two labels
----------
* safe   the edit writes down the repair the checker had already assumed, so
         the corrected file has the same elements, attributes and nesting as
         the tree the checker printed for the broken file.
* guess  the checker's assumption is not usable as a fix (an unclosed quote
         swallows the rest of the file) or there was none (a second element
         with the same id), so the fixer chose. These deserve a look.

Two rules for every edit
------------------------
* Content is never deleted to make an error go away. Only the faulty markup
  itself may go: a stray end tag, a repeated attribute, one stray character.
* A stray character with a name on either side becomes a space, so <a b"c>
  keeps the two attributes the checker saw.

Why several passes
------------------
Some errors make the lexer lose the rest of the file (an unclosed quote, an
unclosed comment, end of file inside a tag). Everything reported after such
a point is a consequence, not a fault of its own. So a pass applies the
edits that come before the first such error, plus the edit for that error,
and the next pass diagnoses the rest again.
"""

from __future__ import annotations

import bisect
import re
from dataclasses import dataclass
from typing import Callable

from lexer import Token, TokenType, tokenize
from ll1_parser import LL1Parser
from tree import CheckError

SAFE = "safe"
GUESS = "guess"

_T = TokenType
_WS = " \t\n\r\f"
_PARSER = LL1Parser()


@dataclass(frozen=True)
class Edit:
    """Replace text[start:end] with `text`. start == end is an insertion."""

    start: int
    end: int
    text: str
    confidence: str
    description: str
    kind: str | None = None  # reported kind, when it differs from the error's
    swallow: bool = False  # the lexer lost the rest of the file at this error


@dataclass
class Fix:
    line: int  # position of the error in the ORIGINAL text
    col: int
    kind: str
    confidence: str
    description: str

    def __str__(self) -> str:
        return f"{self.line}:{self.col}: fixed ({self.confidence}) {self.kind}: {self.description}"


@dataclass
class FixResult:
    source: str
    fixes: list[Fix]
    errors_before: list[CheckError]
    remaining: list[CheckError]
    passes: int


class Ctx:
    """One pass: the current text, its tokens and its diagnostics."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.n = len(text)
        # same convention as the lexer: a line break is "\n" only
        self._line_starts = [0] + [m.end() for m in re.finditer("\n", text)]
        self.tokens, lex_errors = tokenize(text)
        self.errors: list[CheckError] = _PARSER.parse(self.tokens, lex_errors).errors
        self.starts = [self.offset(t.line, t.col) for t in self.tokens]
        self._index = {(t.line, t.col): i for i, t in enumerate(self.tokens)
                       if t.type is not _T.EOF}
        self.closed_by_rename: set[tuple[int, int]] = set()
        self.renames: dict[tuple[int, int], str] = {}  # stray end tag -> new name
        self._ids: set[str] | None = None

    # -- positions ---------------------------------------------------------

    def offset(self, line: int, col: int) -> int:
        return self._line_starts[line - 1] + col - 1

    def pos(self, offset: int) -> tuple[int, int]:
        line = bisect.bisect_right(self._line_starts, offset)
        return line, offset - self._line_starts[line - 1] + 1

    def at(self, error: CheckError) -> int:
        return self.offset(error.line, error.col)

    def line_end(self, offset: int) -> int:
        """Offset of the end of the line `offset` is on (before "\\r\\n" or "\\n")."""
        j = self.text.find("\n", offset)
        if j == -1:
            return self.n
        return j - 1 if j > offset and self.text[j - 1] == "\r" else j

    # -- tokens ------------------------------------------------------------

    def token_at(self, line: int, col: int) -> int | None:
        return self._index.get((line, col))

    def token_before(self, offset: int) -> int | None:
        """Index of the last token that starts before `offset`."""
        i = bisect.bisect_left(self.starts, offset) - 1
        return i if i >= 0 else None

    def token_span(self, i: int) -> tuple[int, int]:
        """[start, end) of token i in the text, following the lexer's rules."""
        tok, start, s, n = self.tokens[i], self.starts[i], self.text, self.n
        T = tok.type
        if T is _T.TEXT or T is _T.RAWTEXT or T is _T.ATTR_NAME:
            return start, start + len(tok.value)
        if T is _T.TAG_OPEN or T is _T.VOID_OPEN:
            return start, start + 1 + len(tok.value)
        if T is _T.EQ or T is _T.TAG_END:
            return start, start + 1
        if T is _T.SELF_CLOSE:
            return start, start + 2
        if T is _T.ATTR_VALUE:
            if start < n and s[start] in "\"'":
                end = start + 1 + len(tok.value)
                return start, end + 1 if end < n and s[end] == s[start] else end
            return start, start + len(tok.value)
        if T is _T.END_TAG:
            k = start + 2 + len(tok.value)
            while k < n and s[k] in _WS:
                k += 1
            if k < n and s[k] == ">":
                return start, k + 1
            j = s.find(">", k)
            return start, n if j == -1 else j + 1
        if T is _T.COMMENT:
            if s.startswith("<!--", start):
                j = s.find("-->", start + 4)
                return start, n if j == -1 else j + 3
            j = s.find(">", start + 2)
            return start, n if j == -1 else j + 1
        if T is _T.DOCTYPE:
            j = s.find(">", start + 9)
            return start, n if j == -1 else j + 1
        return start, start  # EOF

    def ids(self) -> set[str]:
        """Every id value in the document (and the new ones handed out this pass)."""
        if self._ids is None:
            toks = self.tokens
            self._ids = {
                toks[i + 2].value
                for i in range(len(toks) - 2)
                if toks[i].type is _T.ATTR_NAME and toks[i].value == "id"
                and toks[i + 1].type is _T.EQ and toks[i + 2].type is _T.ATTR_VALUE
            }
        return self._ids


Rule = Callable[[Ctx, CheckError], "Edit | None"]
RULES: dict[str, Rule] = {}


def rule(*kinds: str) -> Callable[[Rule], Rule]:
    def register(fn: Rule) -> Rule:
        for kind in kinds:
            RULES[kind] = fn
        return fn
    return register


# ------------------------------------------------------------------ the loop


def _prepare(ctx: Ctx) -> "tuple[Edit, CheckError] | None":
    """Whole-pass analysis that must run before the per-error rules."""
    _plan_renames(ctx)
    return _runaway_quote(ctx)


def _collect(ctx: Ctx) -> list[tuple[Edit, CheckError]]:
    """Choose this pass's edits: one per error, cut at the first swallowing one."""
    found: list[tuple[Edit, CheckError]] = []
    special = _prepare(ctx)
    if special is not None:
        found.append(special)
    for error in ctx.errors:
        fn = RULES.get(error.kind)
        edit = fn(ctx, error) if fn else None
        if edit is not None:
            found.append((edit, error))

    cut, keep = ctx.n + 1, None
    for edit, error in found:
        if edit.swallow:
            where = min(ctx.at(error), edit.start)
            if where < cut:
                cut, keep = where, edit
    found = [(ed, er) for ed, er in found if ed is keep or ed.start < cut]

    # Inserts at one point: close the innermost element first.
    def order(pair: tuple[Edit, CheckError]):
        edit, error = pair
        at = ctx.at(error)
        return edit.start, edit.end, -at if error.kind == "unclosed-element" else at
    found.sort(key=order)

    chosen: list[tuple[Edit, CheckError]] = []
    last_end = -1
    for edit, error in found:
        if edit.start < last_end:  # overlaps an edit already chosen
            continue
        chosen.append((edit, error))
        last_end = max(last_end, edit.end)
    return chosen


def _to_original(offset: int, history: list[list[tuple[int, int, int]]]) -> int:
    """Map an offset in the current text back through every applied pass."""
    for applied in reversed(history):
        delta = 0
        for start, end, new_len in applied:
            out = start + delta
            if offset < out:
                break
            if offset < out + new_len:  # inside text the fixer wrote
                offset, delta = start, 0
                break
            delta += new_len - (end - start)
        offset -= delta
    return offset


def fix(source: str, max_passes: int | None = None) -> FixResult:
    """Correct `source`; see the module docstring."""
    if max_passes is None:  # every pass makes an edit; a tag needs a few at most
        max_passes = 50 + 4 * source.count("<")
    text = source
    first = Ctx(source)
    ctx = first
    fixes: list[Fix] = []
    history: list[list[tuple[int, int, int]]] = []
    passes = 0
    while ctx.errors and passes < max_passes:
        chosen = _collect(ctx)
        if not chosen:
            break
        out: list[str] = []
        applied: list[tuple[int, int, int]] = []
        prev = 0
        for edit, error in chosen:
            line, col = first.pos(_to_original(ctx.at(error), history))
            fixes.append(Fix(line, col, edit.kind or error.kind, edit.confidence,
                             edit.description))
            out.append(text[prev:edit.start])
            out.append(edit.text)
            applied.append((edit.start, edit.end, len(edit.text)))
            prev = edit.end
        out.append(text[prev:])
        text = "".join(out)
        history.append(applied)
        passes += 1
        ctx = Ctx(text)
    fixes.sort(key=lambda f: (f.line, f.col))
    return FixResult(text, fixes, first.errors, ctx.errors, passes)


# --------------------------------------------------- rules: the tree builder


def _left_over_blank(text: str, offset: int, floor: int = 0) -> int:
    while offset > floor and text[offset - 1] in _WS:
        offset -= 1
    return offset


def _plan_renames(ctx: Ctx) -> None:
    """Pair a stray end tag with the open element it most likely meant to close.

    <div><em>a</span> b</div>: </span> matches nothing, and <em>, the innermost
    element open at that point, is itself never closed. One edit (rename the
    end tag) answers both errors.
    """
    unclosed = {(e.line, e.col): e for e in ctx.errors if e.kind == "unclosed-element"}
    for e in ctx.errors:
        if e.kind != "stray-end-tag" or e.related is None:
            continue
        target = unclosed.get(e.related)
        if target is None or e.related in ctx.closed_by_rename:
            continue
        if target.related is None or ctx.offset(*target.related) < ctx.at(e):
            continue
        i = ctx.token_at(*e.related)
        if i is None:
            continue
        ctx.closed_by_rename.add(e.related)
        ctx.renames[(e.line, e.col)] = ctx.tokens[i].value


@rule("unclosed-element")
def _unclosed_element(ctx: Ctx, e: CheckError) -> Edit | None:
    i = ctx.token_at(e.line, e.col)
    if i is None or e.related is None or (e.line, e.col) in ctx.closed_by_rename:
        return None
    if ctx.tokens[i].type is _T.VOID_OPEN:
        return None  # reported only because its own tag is malformed
    name = ctx.tokens[i].value
    at = _left_over_blank(ctx.text, ctx.offset(*e.related), ctx.token_span(i)[1])
    return Edit(at, at, f"</{name}>", SAFE, f"inserted </{name}>")


@rule("stray-end-tag")
def _stray_end_tag(ctx: Ctx, e: CheckError) -> Edit | None:
    i = ctx.token_at(e.line, e.col)
    if i is None:
        return None
    start, end = ctx.token_span(i)
    old = ctx.tokens[i].value
    new = ctx.renames.get((e.line, e.col))
    if new is not None:
        return Edit(start + 2, start + 2 + len(old), new, GUESS,
                    f"renamed </{old}> to </{new}>")
    return Edit(start, end, "", SAFE, f"removed </{old}>")


@rule("void-end-tag")
def _void_end_tag(ctx: Ctx, e: CheckError) -> Edit | None:
    i = ctx.token_at(e.line, e.col)
    if i is None:
        return None
    start, end = ctx.token_span(i)
    return Edit(start, end, "", SAFE, f"removed </{ctx.tokens[i].value}>")


@rule("duplicate-attribute")
def _duplicate_attribute(ctx: Ctx, e: CheckError) -> Edit | None:
    i = ctx.token_at(e.line, e.col)
    if i is None:
        return None
    toks, last = ctx.tokens, i
    if toks[last + 1].type is _T.EQ:
        last += 1
        if toks[last + 1].type is _T.ATTR_VALUE:
            last += 1
    start, end = ctx.starts[i], ctx.token_span(last)[1]
    return Edit(_left_over_blank(ctx.text, start), end, "", SAFE,
                f"removed repeated {ctx.text[start:end]}")


@rule("duplicate-id")
def _duplicate_id(ctx: Ctx, e: CheckError) -> Edit | None:
    i = ctx.token_at(e.line, e.col)
    if i is None or ctx.tokens[i + 2].type is not _T.ATTR_VALUE:
        return None
    old = ctx.tokens[i + 2].value
    used, k = ctx.ids(), 2
    while f"{old}-{k}" in used:
        k += 1
    new = f"{old}-{k}"
    used.add(new)
    start = ctx.starts[i + 2]
    if ctx.text[start] in "\"'":
        start += 1
    return Edit(start, start + len(old), new, GUESS, f'renamed id "{old}" to "{new}"')


# ------------------------------------------------- rules: inside a start tag

def _drop_char(ctx: Ctx, at: int, kind_text: str) -> Edit:
    """Remove one stray character; unless a blank is next to it, it becomes a space."""
    s = ctx.text
    apart = (at > 0 and s[at - 1] in _WS) or at + 1 >= ctx.n or s[at + 1] in _WS + ">"
    if not apart:
        return Edit(at, at + 1, " ", SAFE, f"replaced stray {kind_text} with a space")
    return Edit(at, at + 1, "", SAFE, f"removed stray {kind_text}")


@rule("missing-gt")
def _missing_gt(ctx: Ctx, e: CheckError) -> Edit | None:
    at = _left_over_blank(ctx.text, ctx.at(e))
    return Edit(at, at, ">", SAFE, "inserted the missing >", swallow=True)


@rule("eof-in-tag")
def _eof_in_tag(ctx: Ctx, e: CheckError) -> Edit | None:
    at = _left_over_blank(ctx.text, ctx.n, ctx.at(e) + 1)
    return Edit(at, at, ">", SAFE, "closed the tag with >", swallow=True)


@rule("missing-space")
def _missing_space(ctx: Ctx, e: CheckError) -> Edit | None:
    at = ctx.at(e)
    return Edit(at, at, " ", SAFE, "inserted a space between attributes")


@rule("missing-attr-value")
def _missing_attr_value(ctx: Ctx, e: CheckError) -> Edit | None:
    eq = _left_over_blank(ctx.text, ctx.at(e)) - 1
    if eq < 0 or ctx.text[eq] != "=":
        return None
    return Edit(_left_over_blank(ctx.text, eq), eq + 1, "", SAFE, "removed = with no value")


@rule("bad-attr-name")
def _bad_attr_name(ctx: Ctx, e: CheckError) -> Edit | None:
    at = ctx.at(e)
    return _drop_char(ctx, at, ctx.text[at])


@rule("stray-slash")
def _stray_slash(ctx: Ctx, e: CheckError) -> Edit | None:
    return _drop_char(ctx, ctx.at(e), "/")


@rule("bad-attr-value")
def _bad_attr_value(ctx: Ctx, e: CheckError) -> Edit | None:
    i = ctx.token_at(e.line, e.col)
    if i is None:
        return None
    start, end = ctx.token_span(i)
    value = ctx.text[start:end]
    return Edit(start, end, f'"{value}"', SAFE, f"put {value} in quotes")


@rule("bad-tag-name")
def _bad_tag_name(ctx: Ctx, e: CheckError) -> Edit | None:
    start = end = ctx.at(e)
    while end < ctx.n and ctx.text[end] not in _WS + "/>":
        end += 1
    old = ctx.text[start:end]
    new = re.sub(r"[^A-Za-z0-9-]", "", old)
    if new == old:
        return None
    return Edit(start, end, new, GUESS, f"renamed tag {old} to {new}")


# --------------------------------- rules: text, comments, declarations, quotes

_RAW_NAMES = ("script", "style")


@rule("stray-lt")
def _stray_lt(ctx: Ctx, e: CheckError) -> Edit | None:
    at = ctx.at(e)
    return Edit(at, at + 1, "&lt;", SAFE, "wrote < as &lt;")


@rule("bad-charref")
def _bad_charref(ctx: Ctx, e: CheckError) -> Edit | None:
    at = ctx.at(e)
    return Edit(at, at + 1, "&amp;", SAFE, "wrote & as &amp;")


def _crosses(text: str, start: int, end: int) -> bool:
    """Does text[start:end] run over a line break or into another tag?"""
    return "\n" in text[start:end] or "<" in text[start:end]


@rule("bad-end-tag")
def _bad_end_tag(ctx: Ctx, e: CheckError) -> Edit | None:
    s, n, start = ctx.text, ctx.n, ctx.at(e)
    k = start + 2
    if k < n and s[k].isascii() and s[k].isalpha():
        while k < n and s[k] not in _WS + "/>":
            k += 1
        name = s[start + 2:k]
        j = s.find(">", k)
        if j != -1 and not _crosses(s, k, j):
            return Edit(k, j + 1, ">", SAFE, f"removed the extra text in </{name}>")
        return Edit(k, k, ">", GUESS, f"closed </{name} with >", swallow=True)
    j = s.find(">", k)
    if j != -1 and not s[k:j].strip():
        return Edit(start, j + 1, "", SAFE, f"removed {s[start:j + 1]}")
    return Edit(start, start + 1, "&lt;", GUESS, "wrote </ as &lt;/", swallow=True)


@rule("bogus-declaration")
def _bogus_declaration(ctx: Ctx, e: CheckError) -> Edit | None:
    s, start = ctx.text, ctx.at(e)
    j = s.find(">", start + 2)
    if j != -1 and not _crosses(s, start + 2, j):
        return Edit(start, j + 1, f"<!--{s[start + 2:j]}-->", SAFE,
                    f"rewrote {s[start:j + 1]} as a comment")
    end = ctx.line_end(start)
    return Edit(start, end, f"<!--{s[start + 2:end]}-->", GUESS,
                "rewrote the declaration as a comment ending on its line", swallow=True)


@rule("bad-comment")
def _bad_comment(ctx: Ctx, e: CheckError) -> Edit | None:
    s, start = ctx.text, ctx.at(e) + 4
    end = s.find("-->", start)
    if end == -1:
        return None
    body = s[start:end]
    while "--" in body:
        body = body.replace("--", "- -")
    return Edit(start, end, body, SAFE, "split -- inside the comment")


@rule("eof-in-comment")
def _eof_in_comment(ctx: Ctx, e: CheckError) -> Edit | None:
    start = ctx.at(e) + 4
    end = ctx.line_end(start)
    lt = ctx.text.find("<", start, end)
    at = end if lt == -1 else lt
    return Edit(at, at, "-->", GUESS, "closed the comment with -->", swallow=True)


def _owning_tag(ctx: Ctx, offset: int) -> Token | None:
    """The start tag token that the attribute at `offset` belongs to."""
    i = ctx.token_before(offset)
    while i is not None and i >= 0:
        if ctx.tokens[i].type in (_T.TAG_OPEN, _T.VOID_OPEN):
            return ctx.tokens[i]
        i -= 1
    return None


def _close_quote(ctx: Ctx, quote_at: int, limit: int) -> Edit:
    """Close the quote opened at `quote_at`, somewhere before `limit`.

    Before the first ">" on that line if there is one (before "/>" on a void
    element), otherwise at the end of the line.
    """
    s = ctx.text
    end = min(ctx.line_end(quote_at), limit)
    gt = s.find(">", quote_at + 1, end)
    at = end
    if gt != -1:
        at = gt
        tag = _owning_tag(ctx, quote_at)
        if s[gt - 1] == "/" and gt - 1 > quote_at and tag is not None \
                and tag.type is _T.VOID_OPEN:
            at = gt - 1
    return Edit(at, at, s[quote_at], GUESS, f"closed the quote with {s[quote_at]}",
                kind="unterminated-attr-value", swallow=True)


@rule("unterminated-attr-value")
def _unterminated_attr_value(ctx: Ctx, e: CheckError) -> Edit | None:
    return _close_quote(ctx, ctx.at(e), ctx.n)


_IN_TAG_KINDS = frozenset({
    "missing-space", "bad-attr-name", "bad-attr-value", "missing-attr-value",
    "stray-slash", "missing-gt", "eof-in-tag",
})


def _runaway_quote(ctx: Ctx) -> "tuple[Edit, CheckError] | None":
    """Find an unclosed quote that happens to be closed by a later quote.

    <a href="x>text</a> <b class="y">: the lexer reports no unterminated value
    here, because the value simply runs to the next quote. What gives it away
    is a quoted value that contains a line break, or both "<" and ">" (the
    text up to that later tag), in a tag that has
    malformed attributes after that value (lexer errors; a duplicate attribute
    alone says nothing about quotes).
    """
    toks = ctx.tokens
    error_at = sorted((ctx.at(e), k) for k, e in enumerate(ctx.errors)
                      if e.kind in _IN_TAG_KINDS)
    if not error_at:
        return None
    for i, tok in enumerate(toks):
        if tok.type is not _T.ATTR_VALUE:
            continue
        start, end = ctx.token_span(i)
        if ctx.text[start] not in "\"'" or not ("\n" in tok.value or ("<" in tok.value and ">" in tok.value)):
            continue
        j = i + 1  # end of this tag
        while toks[j].type in (_T.ATTR_NAME, _T.EQ, _T.ATTR_VALUE):
            j += 1
        tag_end = ctx.token_span(j)[1] if toks[j].type in (_T.TAG_END, _T.SELF_CLOSE) \
            else ctx.starts[j]
        k = bisect.bisect_left(error_at, (end, -1))
        if k < len(error_at) and error_at[k][0] <= tag_end:
            edit = _close_quote(ctx, start, end - 1)
            anchor = CheckError(tok.line, tok.col, "unterminated-attr-value", "")
            return edit, anchor
    return None


@rule("bad-doctype")
def _bad_doctype(ctx: Ctx, e: CheckError) -> Edit | None:
    s, start = ctx.text, ctx.at(e)
    j = s.find(">", start + 9)
    if j == -1:
        return None  # eof-in-doctype closes it first
    stop = j + 1
    cross = re.search(r"[\n<]", s[start + 2:j])
    if cross:
        stop = start + 2 + cross.start()
        if s[stop - 1:stop] == "\r":
            stop -= 1
    return Edit(start, stop, "<!DOCTYPE html>", GUESS,
                f"replaced {s[start:stop]} with <!DOCTYPE html>", swallow=bool(cross))


@rule("eof-in-doctype")
def _eof_in_doctype(ctx: Ctx, e: CheckError) -> Edit | None:
    start = ctx.at(e)
    end = ctx.line_end(start)
    lt = ctx.text.find("<", start + 2, end)
    at = end if lt == -1 else lt
    return Edit(at, at, ">", SAFE if at == ctx.n else GUESS, "closed the DOCTYPE with >",
                swallow=True)


@rule("eof-in-rawtext")
def _eof_in_rawtext(ctx: Ctx, e: CheckError) -> Edit | None:
    i = ctx.token_before(ctx.at(e))
    while i is not None and i >= 0:
        tok = ctx.tokens[i]
        if tok.type is _T.TAG_OPEN and tok.value in _RAW_NAMES:
            return Edit(ctx.n, ctx.n, f"</{tok.value}>", SAFE,
                        f"inserted </{tok.value}>", swallow=True)
        i -= 1
    return None
