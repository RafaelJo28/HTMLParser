"""Test data generator and error injector for the HTML Parser and Checker.

generate() writes random but valid HTML pages in the supported subset: a
doctype, head with meta/title/style, nested block and inline elements, lists,
forms, void elements, comments, script, character references, and quoted,
unquoted and boolean attributes. Generated pages have no errors for our
checker or for html5lib.

inject() plants exactly one known error into a page and returns where it is
and which diagnostic the checker should report for it. Positions come from
the lexer's own tokens, so a fault is placed on a real tag, attribute or
text run, never in the middle of one.

    python testgen.py generate --elements 300 --seed 1 -o page.html
    python testgen.py inject page.html --kind stray-end-tag --seed 2 -o bad.html
    python testgen.py corpus out/ --docs 20 --elements 200
    python testgen.py kinds
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
from dataclasses import asdict, dataclass, field

from lexer import TokenType, tokenize

T = TokenType

# ---------------------------------------------------------------- generator

WORDS = ("lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod "
         "tempor incididunt ut labore et dolore magna aliqua enim minim veniam "
         "quis nostrud exercitation ullamco laboris nisi aliquip commodo").split()
CHARREFS = ["&amp;", "&lt;", "&gt;", "&copy;", "&#169;", "&#x27;", "&nbsp;"]
BLOCKS = ["div", "section", "article", "aside", "main"]
INLINE = ["span", "em", "strong", "b", "i", "code", "small"]
CLASSES = ["card", "lead", "note", "muted", "grid", "row", "col", "hero", "item"]


class _Writer:
    def __init__(self, rnd: random.Random, budget: int) -> None:
        self.rnd = rnd
        self.budget = budget  # elements still to write
        self.uid = 0
        self.out: list[str] = []

    def take(self) -> bool:
        if self.budget <= 0:
            return False
        self.budget -= 1
        return True

    def words(self, lo=2, hi=9) -> str:
        r = self.rnd
        ws = [r.choice(WORDS) for _ in range(r.randint(lo, hi))]
        if r.random() < 0.15:
            ws.insert(r.randrange(len(ws) + 1), r.choice(CHARREFS))
        return " ".join(ws)

    def attrs(self, with_id: bool) -> str:
        r = self.rnd
        parts = []
        if with_id:
            self.uid += 1
            parts.append(f'id="n{self.uid}"')
        if r.random() < 0.5:
            parts.append(f'class="{r.choice(CLASSES)}"')
        if r.random() < 0.15:
            parts.append(f"data-k={r.randint(1, 99)}")  # unquoted value
        if r.random() < 0.1:
            parts.append(f"title='{r.choice(WORDS)}'")  # single-quoted value
        return (" " + " ".join(parts)) if parts else ""

    def w(self, s: str) -> None:
        self.out.append(s)

    # phrasing content: text, inline elements, links, br, img
    def phrasing(self, depth: int) -> None:
        r = self.rnd
        self.w(self.words())
        for _ in range(r.randint(0, 3)):
            if not self.take():
                return
            k = r.random()
            if k < 0.12:
                self.w("<br>")
            elif k < 0.22:
                self.w(f'<img src="img/{r.choice(WORDS)}.png" alt="{r.choice(WORDS)}">')
            elif k < 0.40 and depth < 3:
                self.w(f'<a href="/{r.choice(WORDS)}"{self.attrs(r.random() < .3)}>{self.words(1, 3)}</a>')
            else:
                tag = r.choice(INLINE)
                self.w(f"<{tag}{self.attrs(r.random() < .3)}>")
                if depth < 3 and r.random() < 0.3:
                    self.phrasing(depth + 1)
                else:
                    self.w(self.words(1, 4))
                self.w(f"</{tag}>")
            self.w(" " + self.words(1, 5))

    # flow content: blocks, paragraphs, headings, lists, forms, comments
    def flow(self, depth: int, ind: str, max_depth: int) -> None:
        r = self.rnd
        n = r.randint(1, 5)
        for _ in range(n):
            if not self.take():
                return
            k = r.random()
            if k < 0.30 and depth < max_depth:
                tag = r.choice(BLOCKS)
                self.w(f"{ind}<{tag}{self.attrs(True)}>\n")
                self.flow(depth + 1, ind + "  ", max_depth)
                self.w(f"{ind}</{tag}>\n")
            elif k < 0.55:
                self.w(f"{ind}<p{self.attrs(r.random() < .4)}>")
                self.phrasing(0)
                self.w("</p>\n")
            elif k < 0.63:
                h = r.randint(2, 4)
                self.w(f"{ind}<h{h}{self.attrs(True)}>{self.words(2, 5)}</h{h}>\n")
            elif k < 0.75:
                tag = r.choice(["ul", "ol"])
                self.w(f"{ind}<{tag}{self.attrs(r.random() < .5)}>\n")
                for _ in range(r.randint(1, 4)):
                    if not self.take():
                        break
                    self.w(f"{ind}  <li>")
                    self.phrasing(1)
                    self.w("</li>\n")
                self.w(f"{ind}</{tag}>\n")
            elif k < 0.82:
                self.uid += 1
                u = self.uid
                self.w(f'{ind}<form action="/send" method="post">\n'
                       f'{ind}  <label for="f{u}">{self.words(1, 2)}</label>\n'
                       f'{ind}  <input id="f{u}" name="q{u}" type="text" required>\n'
                       f'{ind}  <button type="submit">{self.words(1, 2)}</button>\n'
                       f"{ind}</form>\n")
            elif k < 0.88:
                self.w(f"{ind}<hr>\n")
            elif k < 0.94:
                self.w(f"{ind}<!-- {self.words(2, 6)} -->\n")
            else:
                self.w(f'{ind}<div{self.attrs(True)}><img src="a.png" alt="x"/></div>\n')


def generate(n_elements: int = 200, seed: int = 0, max_depth: int = 8) -> str:
    """Return a valid HTML page with about `n_elements` elements."""
    rnd = random.Random(seed)
    wr = _Writer(rnd, n_elements)
    head = ('<!DOCTYPE html>\n<html lang="en">\n<head>\n'
            '  <meta charset="utf-8">\n'
            '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f"  <title>{wr.words(2, 4)}</title>\n"
            '  <link rel="stylesheet" href="site.css">\n'
            "  <style>\n    .card > p { margin: 0 }  /* a < b */\n  </style>\n"
            "</head>\n<body>\n")
    wr.w(head)
    wr.w('  <header id="top">\n    <nav>\n      <ul>\n')
    for w in rnd.sample(WORDS, 3):
        wr.w(f'        <li><a href="/{w}">{w}</a></li>\n')
    wr.w("      </ul>\n    </nav>\n  </header>\n")
    wr.w('  <main id="content">\n')
    while wr.budget > 0:
        wr.flow(0, "    ", max_depth)
    wr.w("  </main>\n")
    wr.w('  <footer><p>&copy; 2026 <a href="/about">about</a></p></footer>\n')
    wr.w("  <script>\n    if (a < b && c > d) { document.title = '</p>'; }\n  </script>\n")
    wr.w("</body>\n</html>\n")
    return "".join(wr.out)


# ---------------------------------------------------------------- injector

@dataclass
class Injection:
    kind: str
    description: str
    line: int  # where the source was changed
    col: int
    expected: list[str]  # diagnostics the checker should report (at least one)
    fault_lines: list[int] = field(default_factory=list)  # lines a good report points at

    def to_dict(self) -> dict:
        return asdict(self)


# kind -> (description, expected diagnostic kinds, level)
KINDS: dict[str, tuple[str, list[str], str]] = {
    "drop-end-tag": ("remove one end tag", ["unclosed-element"], "tree"),
    "stray-end-tag": ("insert an end tag that matches no open element", ["stray-end-tag"], "tree"),
    "mismatched-end-tag": ("rename one end tag (</div> -> </span>)",
                           ["stray-end-tag", "unclosed-element"], "tree"),
    "void-end-tag": ("give a void element an end tag (<br></br>)", ["void-end-tag"], "tree"),
    "duplicate-attribute": ("repeat an attribute in one tag", ["duplicate-attribute"], "tree"),
    "duplicate-id": ("reuse another element's id", ["duplicate-id"], "tree"),
    "missing-gt": ("delete the '>' of a start tag", ["missing-gt"], "lexer"),
    "unterminated-attr-value": ("delete the closing quote of the last attribute value",
                                ["unterminated-attr-value"], "lexer"),
    "bad-charref": ("put a bare '&' in text", ["bad-charref"], "lexer"),
    "stray-lt": ("put a bare '<' in text", ["stray-lt"], "lexer"),
    "unterminated-comment": ("delete the '-->' of the last comment", ["eof-in-comment"], "lexer"),
}


def _offsets(src: str):
    starts = [0]
    for i, c in enumerate(src):
        if c == "\n":
            starts.append(i + 1)
    return lambda line, col: starts[line - 1] + col - 1


def _line_col(src: str, off: int) -> tuple[int, int]:
    line = src.count("\n", 0, off) + 1
    return line, off - (src.rfind("\n", 0, off) + 1) + 1


def inject(src: str, kind: str, seed: int = 0) -> tuple[str, Injection]:
    """Plant one error of `kind` in `src`; return (bad_src, Injection)."""
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}; choose from {', '.join(KINDS)}")
    rnd = random.Random(seed)
    tokens, _ = tokenize(src)
    off = _offsets(src)

    def at(tok):
        return off(tok.line, tok.col)

    def tag_end(o):  # index just past the '>' that ends the tag starting at o
        return src.index(">", o) + 1

    # match end tags to start tags with a stack (the source is valid)
    start_of: dict[int, object] = {}
    same_name_above: dict[int, list] = {}  # enclosing open elements with the same name
    stack = []
    for i, t in enumerate(tokens):
        if t.type is T.TAG_OPEN:
            j = i + 1
            while tokens[j].type not in (T.TAG_END, T.SELF_CLOSE):
                j += 1
            if tokens[j].type is T.TAG_END:
                stack.append(t)
        elif t.type is T.END_TAG:
            start_of[i] = stack.pop()
            same_name_above[i] = [s.line for s in stack if s.value == t.value]

    ends = [(i, t) for i, t in enumerate(tokens)
            if t.type is T.END_TAG and t.value not in ("html", "body", "head")]
    starts = [t for t in tokens if t.type in (T.TAG_OPEN, T.VOID_OPEN)]
    texts = [t for t in tokens if t.type is T.TEXT and t.value.strip()
             and len(t.value.strip()) > 3]

    desc, expected, _ = KINDS[kind]
    fault: list[int] = []

    if kind == "drop-end-tag":
        i, t = rnd.choice(ends)
        o = at(t)
        bad = src[:o] + src[tag_end(o):]
        # the checker may blame an enclosing element of the same name instead
        fault = [start_of[i].line, *same_name_above[i]]
    elif kind == "stray-end-tag":
        i, t = rnd.choice(ends)
        o = tag_end(at(t))
        bad = src[:o] + "</blockquote>" + src[o:]  # never generated, so never open
    elif kind == "mismatched-end-tag":
        i, t = rnd.choice([(i, t) for i, t in ends if t.value != "span"])
        o = at(t)
        bad = src[:o] + "</span>" + src[tag_end(o):]
        fault = [start_of[i].line]
    elif kind == "void-end-tag":
        t = rnd.choice([t for t in tokens if t.type is T.VOID_OPEN and t.value == "br"]
                       or [t for t in tokens if t.type is T.VOID_OPEN])
        o = tag_end(at(t))
        bad = src[:o] + f"</{t.value}>" + src[o:]
    elif kind == "duplicate-attribute":
        names = [i for i, t in enumerate(tokens) if t.type is T.ATTR_NAME
                 and tokens[i - 1].type in (T.TAG_OPEN, T.VOID_OPEN)]
        i = rnd.choice(names)
        name = tokens[i].value
        j = i + 1
        while tokens[j].type not in (T.TAG_END, T.SELF_CLOSE):
            j += 1
        o = at(tokens[j])
        bad = src[:o] + f' {name}="dup"' + src[o:]
        fault = [tokens[i].line]
    elif kind == "duplicate-id":
        ids = [i for i, t in enumerate(tokens) if t.type is T.ATTR_NAME and t.value == "id"]
        a, b = sorted(rnd.sample(ids, 2))
        first = tokens[a + 2].value
        vt = tokens[b + 2]  # ATTR_VALUE of the second id, at its opening quote
        o = at(vt)
        bad = src[:o] + f'"{first}"' + src[src.index('"', o + 1) + 1:]
        fault = [tokens[a].line]
    elif kind == "missing-gt":
        # a start tag with attributes, directly followed by another tag.
        # (Without attributes, "<li<a" would lex as one bad tag name.)
        cands = [t for i, t in enumerate(tokens) if t.type is T.TAG_END
                 and tokens[i - 1].type in (T.ATTR_VALUE, T.ATTR_NAME)
                 and tokens[i + 1].type in (T.TAG_OPEN, T.VOID_OPEN)
                 and src[at(t) + 1] == "<"]
        if cands:
            t = rnd.choice(cands)
            o = at(t)
            bad = src[:o] + src[o + 1:]
        else:  # no such tag in a small page: plant one without its '>'
            t = rnd.choice([t for t in tokens if t.type is T.TAG_OPEN and t.value == "p"]
                           or [t for t in tokens if t.type is T.TAG_OPEN])
            o = at(t)
            bad = src[:o] + '<span class="x"' + src[o:]
    elif kind == "unterminated-attr-value":
        # the last double-quoted value in the page: no later quote can close it
        vals = [t for t in tokens if t.type is T.ATTR_VALUE and src[at(t)] == '"']
        t = vals[-1]
        o = at(t)
        close = src.index('"', o + 1)
        bad = src[:close] + src[close + 1:]
    elif kind == "bad-charref":
        t = rnd.choice(texts)
        o = at(t) + src[at(t):].index(t.value.strip()[0]) + 1
        bad = src[:o] + " & " + src[o:]
    elif kind == "stray-lt":
        t = rnd.choice(texts)
        o = at(t) + src[at(t):].index(t.value.strip()[0]) + 1
        bad = src[:o] + " < " + src[o:]
    elif kind == "unterminated-comment":
        comments = [t for t in tokens if t.type is T.COMMENT]
        if not comments:  # make sure there is one
            o = src.index("<main")
            src = src[:o] + "<!-- note -->\n" + src[o:]
            return inject(src, kind, seed)
        t = comments[-1]  # the last one, so no later "-->" can close it
        o = src.index("-->", at(t))
        bad = src[:o] + src[o + 3:]
    else:  # pragma: no cover
        raise AssertionError(kind)

    k = next((i for i, (x, y) in enumerate(zip(src, bad)) if x != y), min(len(src), len(bad)))
    line, col = _line_col(bad, k)
    return bad, Injection(kind, desc, line, col, list(expected), sorted({line, *fault}))


# ---------------------------------------------------------------- CLI

def _write(path: str | None, text: str) -> None:
    if path in (None, "-"):
        sys.stdout.write(text)
    else:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)


def _main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Generate test HTML and inject known errors.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="write one valid page")
    g.add_argument("--elements", type=int, default=200)
    g.add_argument("--seed", type=int, default=0)
    g.add_argument("-o", "--output")

    i = sub.add_parser("inject", help="plant one error in a page")
    i.add_argument("FILE")
    i.add_argument("--kind", required=True, choices=list(KINDS))
    i.add_argument("--seed", type=int, default=0)
    i.add_argument("-o", "--output")

    c = sub.add_parser("corpus", help="write valid pages, one bad copy per error kind, and manifest.json")
    c.add_argument("DIR")
    c.add_argument("--docs", type=int, default=10)
    c.add_argument("--elements", type=int, default=200)
    c.add_argument("--seed", type=int, default=0)

    sub.add_parser("kinds", help="list the error kinds")
    a = ap.parse_args(argv)

    if a.cmd == "generate":
        _write(a.output, generate(a.elements, a.seed))
    elif a.cmd == "inject":
        try:
            with open(a.FILE, encoding="utf-8") as fh:
                src = fh.read()
        except OSError as exc:
            print(f"{a.FILE}: {exc}", file=sys.stderr)
            return 2
        bad, inj = inject(src, a.kind, a.seed)
        _write(a.output, bad)
        print(json.dumps(inj.to_dict()), file=sys.stderr)
    elif a.cmd == "corpus":
        os.makedirs(os.path.join(a.DIR, "valid"), exist_ok=True)
        os.makedirs(os.path.join(a.DIR, "invalid"), exist_ok=True)
        manifest = []
        for d in range(a.docs):
            name = f"page{d:03d}.html"
            src = generate(a.elements, a.seed + d)
            _write(os.path.join(a.DIR, "valid", name), src)
            manifest.append({"file": f"valid/{name}", "injection": None})
            for kind in KINDS:
                bad, inj = inject(src, kind, a.seed + d)
                bname = f"page{d:03d}-{kind}.html"
                _write(os.path.join(a.DIR, "invalid", bname), bad)
                manifest.append({"file": f"invalid/{bname}", "injection": inj.to_dict()})
        _write(os.path.join(a.DIR, "manifest.json"), json.dumps(manifest, indent=2) + "\n")
        print(f"wrote {len(manifest)} files to {a.DIR}", file=sys.stderr)
    else:
        w = max(map(len, KINDS))
        for k, (desc, exp, level) in KINDS.items():
            print(f"{k:<{w}}  {level:<5}  {desc}  -> {', '.join(exp)}")
    return 0


if __name__ == "__main__":
    sys.exit(_main())
