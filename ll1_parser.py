"""Table-driven LL(1) parser for the HTML Parser and Checker.

Replaces simple_driver.py. The parser keeps an explicit stack of grammar
symbols, picks productions from the parse table in grammar.py, and drives the
TreeBuilder as terminals are matched, so check() has the same signature and
output format as the stand-in driver.

Division of labour
------------------
* lexer.py       character-level errors (bad attribute names, EOF in a tag, ...)
* this parser    token-level syntax: which token may follow which
* tree.py        name-level checks: end-tag matching, unclosed elements,
                 void end tags, duplicate attributes and ids

Panic-mode recovery (synchronising on FIRST/FOLLOW)
---------------------------------------------------
* Terminal X on top of stack, lookahead a != X: pop X, as if it were inserted.
* Nonterminal A with no entry M[A, a]:
    - a in FOLLOW(A), a is EOF, or a symbol lower on the stack can take a
                                 -> pop A (A treated as absent)
    - otherwise                  -> skip a
  (Adding what higher-level constructs start with to the sync set is the
  refinement from Aho et al., §4.4.5; without it "<div class=x<p>" would
  skip the <p>.)
  Skipping repeats until the lookahead is in FIRST(A) or FOLLOW(A).
* Unbalanced end tags are delegated, not reported twice. A missing END_TAG
  at end of file is inserted silently, and an END_TAG left over at document
  level is passed to the tree builder; the tree builder then reports
  "unclosed-element" / "stray-end-tag" with the tag names.
* No error is reported if the lexer already reported one between the last
  matched token (or the "<" of the tag being read) and this one, and none is reported again until a terminal is
  matched (no cascades).

Run as a script:
    python ll1_parser.py page.html [--trace] [--parse-tree]
    python ll1_parser.py --grammar
"""

from __future__ import annotations

import argparse
import bisect
import sys
from dataclasses import dataclass, field

from grammar import EPS, HTML_GRAMMAR, Grammar
from lexer import Token, TokenType, tokenize
from tree import Attr, CheckError, Node, TreeBuilder

_EOF = TokenType.EOF.name


@dataclass(slots=True)
class ParseNode:
    """Node of the concrete parse tree (only built when asked for)."""
    symbol: str
    token: Token | None = None
    children: list = field(default_factory=list)
    missing: bool = False  # inserted or dropped by error recovery

    def pretty(self, indent: int = 0) -> str:
        lines = []
        stack = [(self, indent)]
        while stack:  # iterative, so deep documents do not hit the recursion limit
            n, d = stack.pop()
            pad = "  " * d
            if n.token is not None:
                lines.append(f"{pad}{n.symbol} {n.token.value!r}")
            elif n.missing:
                lines.append(f"{pad}{n.symbol} <missing>")
            elif not n.children:
                lines.append(f"{pad}{n.symbol} → {EPS}")
            else:
                lines.append(f"{pad}{n.symbol}")
            stack.extend((c, d + 1) for c in reversed(n.children))
        return "\n".join(lines)


@dataclass(slots=True)
class TraceStep:
    step: int
    stack: list  # bottom ... top
    lookahead: Token
    action: str


@dataclass
class ParseResult:
    document: Node
    errors: list  # CheckError: lexer + parser + tree builder, sorted by position
    syntax_errors: list  # the parser's own errors only
    trace: list
    parse_tree: ParseNode | None

    def format_trace(self, stack_width: int = 44) -> str:
        out = [
            f"{'#':>5}  {'Stack (top at right)':<{stack_width}}  {'Lookahead':<20}  Action",
            "-" * (stack_width + 72),
        ]
        for s in self.trace:
            st = " ".join(s.stack)
            if len(st) > stack_width:
                st = "…" + st[-(stack_width - 1):]
            la = s.lookahead.type.name
            if s.lookahead.value and s.lookahead.type.name in ("TAG_OPEN", "VOID_OPEN", "END_TAG"):
                la += f" {s.lookahead.value}"
            out.append(f"{s.step:>5}  {st:<{stack_width}}  {la:<20}  {s.action}")
        return "\n".join(out)


class LL1Parser:
    def __init__(self, grammar: Grammar = HTML_GRAMMAR, trace: bool = False,
                 parse_tree: bool = False) -> None:
        self.g = grammar
        self.trace_on = trace
        self.tree_on = parse_tree
        grammar.productions_of_start = next(
            p.index for p in grammar.productions if p.lhs == grammar.start)
        self.expected = {
            a: sorted(t for (b, t) in grammar.table if b == a) for a in grammar.nonterminals
        }

    def parse(self, tokens: list[Token], lex_errors=()) -> ParseResult:
        g, table, prods = self.g, self.g.table, self.g.productions
        is_terminal = g.is_terminal
        follow = g.follow
        builder = TreeBuilder()
        syntax: list[CheckError] = []
        trace: list[TraceStep] = []
        lex_pos = sorted((e.line, e.col) for e in lex_errors)

        if not tokens or tokens[-1].type is not TokenType.EOF:
            last = tokens[-1] if tokens else None
            tokens = list(tokens) + [Token(TokenType.EOF, "", last.line if last else 1,
                                           last.col if last else 1)]

        root = ParseNode(g.start) if self.tree_on else None
        stack: list = [(g.start, root)]
        i = 0
        step = 0
        recovering = False
        prev_pos = (0, 0)  # position of the last matched token
        pending = None  # (open token, attrs) of a start tag being read
        document = None

        # ---- semantic actions: feed the tree builder ----
        def flush():
            nonlocal pending
            if pending is not None:  # tag never got its '>': same as simple_driver
                t, attrs = pending
                builder.on_open(t.value, attrs, t.line, t.col, leaf=False)
                pending = None

        def act(tok: Token):
            nonlocal pending, document
            T = tok.type
            if T is TokenType.ATTR_NAME:
                if pending is not None:
                    pending[1].append(Attr(tok.value, None, tok.line, tok.col))
            elif T is TokenType.ATTR_VALUE:
                if pending is not None and pending[1]:
                    pending[1][-1].value = tok.value
            elif T is TokenType.EQ:
                pass
            elif T is TokenType.TAG_END or T is TokenType.SELF_CLOSE:
                if pending is not None:
                    t, attrs = pending
                    leaf = t.type is TokenType.VOID_OPEN or T is TokenType.SELF_CLOSE
                    builder.on_open(t.value, attrs, t.line, t.col, leaf=leaf)
                    pending = None
            else:
                flush()
                if T is TokenType.TAG_OPEN or T is TokenType.VOID_OPEN:
                    pending = (tok, [])
                elif T is TokenType.TEXT:
                    builder.on_text(tok.value, tok.line, tok.col)
                elif T is TokenType.END_TAG:
                    builder.on_end(tok.value, tok.line, tok.col)
                elif T is TokenType.RAWTEXT:
                    builder.on_rawtext(tok.value, tok.line, tok.col)
                elif T is TokenType.COMMENT:
                    builder.on_comment(tok.value, tok.line, tok.col)
                elif T is TokenType.DOCTYPE:
                    builder.on_doctype(tok.value, tok.line, tok.col)
                elif T is TokenType.EOF:
                    document, _ = builder.finish(tok.line, tok.col)

        def lexer_explained(tok: Token) -> bool:
            # the lexer reports some errors at the tag's "<", so look back to it
            lo = (pending[0].line, pending[0].col) if pending is not None else prev_pos
            k = bisect.bisect_left(lex_pos, lo)
            return k < len(lex_pos) and lex_pos[k] <= (tok.line, tok.col)

        def report(tok: Token, message: str) -> None:
            nonlocal recovering
            if not recovering and not lexer_explained(tok):
                syntax.append(CheckError(tok.line, tok.col, "syntax-error", message))
            recovering = True

        def accepted_below(a: str) -> bool:
            # Can some symbol further down the stack deal with `a`? If so, pop
            # instead of skipping, so a tag missing its ">" does not swallow
            # the next tag.
            for s_, _ in reversed(stack[:-1]):
                if s_ == a or (not is_terminal(s_) and (s_, a) in table):
                    return True
            return False

        def log(tok: Token, action: str) -> None:
            if self.trace_on:
                trace.append(TraceStep(step, [s for s, _ in stack], tok, action))

        while stack:
            step += 1
            sym, node = stack[-1]
            tok = tokens[i]
            a = tok.type.name

            if is_terminal(sym):
                if sym == a:
                    log(tok, f"match {a}")
                    stack.pop()
                    if node is not None:
                        node.token = tok
                    act(tok)
                    recovering = False
                    prev_pos = (tok.line, tok.col)
                    if a == _EOF:
                        break
                    i += 1
                elif sym == _EOF:
                    # Input left after a complete document. An END_TAG here is
                    # an unbalanced end tag: the tree builder reports it by name.
                    if a == "END_TAG":
                        log(tok, "END_TAG at document level → tree builder; push Content")
                        act(tok)
                        prev_pos = (tok.line, tok.col)
                    else:
                        report(tok, f"unexpected {a} at document level")
                        log(tok, f"ERROR: skip {a}; push Content")
                    i += 1
                    cont = ParseNode("Content") if root is not None else None
                    if root is not None:
                        root.children.insert(len(root.children) - 1, cont)
                    stack.append(("Content", cont))
                else:
                    if sym == "END_TAG":
                        # element left open: tree builder reports unclosed-element
                        log(tok, "END_TAG missing → tree builder; pop END_TAG")
                    else:
                        report(tok, f"expected {sym}, found {a}")
                        log(tok, f"ERROR: pop {sym} (insert)")
                    stack.pop()
                    if node is not None:
                        node.missing = True
                continue

            p = table.get((sym, a))
            if p is None and a == "END_TAG" and sym == g.start:
                # stray end tag before any content: expand Document as usual;
                # the EOF rule below hands the END_TAG to the tree builder
                p = g.productions_of_start
            if p is not None:
                prod = prods[p]
                log(tok, str(prod))
                stack.pop()
                if node is not None:
                    kids = [ParseNode(s) for s in prod.rhs]
                    node.children = kids
                    for s, k in zip(reversed(prod.rhs), reversed(kids)):
                        stack.append((s, k))
                else:
                    for s in reversed(prod.rhs):
                        stack.append((s, None))
                continue

            if a == _EOF or a in follow[sym] or accepted_below(a):
                report(tok, f"{sym} cannot start with {a}; expected one of "
                            f"{', '.join(self.expected[sym])}")
                log(tok, f"ERROR: pop {sym} (sync on FOLLOW)")
                stack.pop()
                if node is not None:
                    node.missing = True
            else:
                report(tok, f"unexpected {a} while parsing {sym}; expected one of "
                            f"{', '.join(self.expected[sym])}")
                log(tok, f"ERROR: skip {a}")
                i += 1

        if document is None:  # defensive: the loop always matches EOF
            flush()
            document, _ = builder.finish(tokens[-1].line, tokens[-1].col)

        merged = [CheckError(e.line, e.col, e.kind, e.message) for e in lex_errors]
        merged += builder.errors + syntax
        merged.sort(key=lambda e: (e.line, e.col))
        return ParseResult(document, merged, syntax, trace, root)


def parse(source: str, trace: bool = False, parse_tree: bool = False) -> ParseResult:
    tokens, lex_errors = tokenize(source)
    return LL1Parser(trace=trace, parse_tree=parse_tree).parse(tokens, lex_errors)


def check(source: str) -> tuple[Node, list[CheckError]]:
    """Lex `source`, parse it, build the tree; return (document, errors).

    Drop-in replacement for simple_driver.check.
    """
    r = parse(source)
    return r.document, r.errors


def _main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="LL(1) parser: trace and parse-tree view")
    ap.add_argument("FILE", nargs="?", help="HTML file")
    ap.add_argument("--grammar", action="store_true",
                    help="print productions, FIRST/FOLLOW sets and the parse table")
    ap.add_argument("--trace", action="store_true", help="print every parser step")
    ap.add_argument("--parse-tree", action="store_true", help="print the concrete parse tree")
    args = ap.parse_args(argv)

    if args.grammar:
        import grammar
        grammar._main()
        if not args.FILE:
            return 0
    if not args.FILE:
        ap.error("give a FILE or --grammar")
    try:
        with open(args.FILE, encoding="utf-8") as fh:
            source = fh.read()
    except OSError as exc:
        print(f"{args.FILE}: {exc}", file=sys.stderr)
        return 2

    r = parse(source, trace=args.trace, parse_tree=args.parse_tree)
    if args.trace:
        print(r.format_trace())
    if args.parse_tree:
        print(r.parse_tree.pretty())
    for e in r.errors:
        print(f"{args.FILE}:{e.line}:{e.col}: {e.kind}: {e.message}", file=sys.stderr)
    print(f"{len(r.errors)} error(s)" if r.errors else "no errors", file=sys.stderr)
    return 1 if r.errors else 0


if __name__ == "__main__":
    sys.exit(_main())
