"""LL(1) grammar for the HTML subset: FIRST/FOLLOW sets, parse table, conflict check.

Terminals are the names of lexer.TokenType members. Run as a script to print
the productions, FIRST/FOLLOW sets and the parse table:

    python grammar.py
"""

from __future__ import annotations

import sys

EOF = "EOF"

EPS = "ε"


class Production:
    __slots__ = ("index", "lhs", "rhs")

    def __init__(self, index, lhs, rhs):
        self.index, self.lhs, self.rhs = index, lhs, tuple(rhs)

    def __str__(self):
        return f"{self.lhs} → {' '.join(self.rhs) if self.rhs else EPS}"


class GrammarError(Exception):
    pass


class Grammar:
    def __init__(self, start, rules):
        """rules: list of (lhs, rhs_list); an empty rhs means ε."""
        self.start = start
        self.productions = [Production(i, l, r) for i, (l, r) in enumerate(rules)]
        self.nonterminals = list(dict.fromkeys(p.lhs for p in self.productions))
        nts = set(self.nonterminals)
        self.terminals = list(dict.fromkeys(
            s for p in self.productions for s in p.rhs if s not in nts))
        if EOF not in self.terminals:
            self.terminals.append(EOF)
        for p in self.productions:
            for s in p.rhs:
                if s == EPS:
                    raise GrammarError(f"write ε as an empty rhs in: {p}")
        self.first = self._compute_first()
        self.follow = self._compute_follow()
        self.table, self.conflicts = self._build_table()

    def is_terminal(self, s):
        return s not in self.first

    # ---------- FIRST ----------
    def first_of(self, seq):
        """FIRST of a symbol sequence; contains EPS if the whole sequence is nullable."""
        out = set()
        for s in seq:
            f = {s} if self.is_terminal(s) else self.first[s]
            out |= f - {EPS}
            if EPS not in f:
                return out
        out.add(EPS)
        return out

    def _compute_first(self):
        self.first = {a: set() for a in self.nonterminals}
        changed = True
        while changed:                       # fixed-point iteration
            changed = False
            for p in self.productions:
                new = self.first_of(p.rhs)
                if not new <= self.first[p.lhs]:
                    self.first[p.lhs] |= new
                    changed = True
        return self.first

    # ---------- FOLLOW ----------
    def _compute_follow(self):
        follow = {a: set() for a in self.nonterminals}
        follow[self.start].add(EOF)
        changed = True
        while changed:
            changed = False
            for p in self.productions:
                for i, b in enumerate(p.rhs):
                    if self.is_terminal(b):
                        continue
                    rest = self.first_of(p.rhs[i + 1:])
                    new = rest - {EPS}
                    if EPS in rest:
                        new |= follow[p.lhs]
                    if not new <= follow[b]:
                        follow[b] |= new
                        changed = True
        return follow

    # ---------- table + conflict check ----------
    def _build_table(self):
        table, conflicts = {}, []
        for p in self.productions:
            f = self.first_of(p.rhs)
            targets = (f - {EPS}) | (self.follow[p.lhs] if EPS in f else set())
            for a in targets:
                key = (p.lhs, a)
                if key in table and table[key] != p.index:
                    conflicts.append((p.lhs, a, table[key], p.index))
                else:
                    table[key] = p.index
        return table, conflicts

    def is_ll1(self):
        return not self.conflicts

    def check(self):
        if self.conflicts:
            raise GrammarError("not LL(1):\n" + self.format_conflicts())
        return self

    # ---------- pretty printing (for the report / trace mode) ----------
    def format_conflicts(self):
        if not self.conflicts:
            return "No conflicts: grammar is LL(1)."
        return "\n".join(
            f"  M[{a}, {t}]: {self.productions[p1]}  vs  {self.productions[p2]}"
            for a, t, p1, p2 in self.conflicts)

    def format_productions(self):
        return "\n".join(f"{p.index:>3}. {p}" for p in self.productions)

    def format_first_follow(self):
        def fmt(s):
            return "{ " + ", ".join(sorted(s, key=lambda x: (x == EPS, x == EOF, x))) + " }"
        w = max(map(len, self.nonterminals))
        rows = [f"{'Nonterminal':<{w}}  FIRST / FOLLOW"]
        for a in self.nonterminals:
            rows.append(f"{a:<{w}}  FIRST  = {fmt(self.first[a])}")
            rows.append(f"{'':<{w}}  FOLLOW = {fmt(self.follow[a])}")
        return "\n".join(rows)

    def format_table(self):
        """Parse table: one row per nonterminal, cell = production number."""
        cols = self.terminals
        w = max(map(len, self.nonterminals))
        cw = [max(len(c), 3) for c in cols]
        head = " " * w + " | " + " | ".join(c.ljust(x) for c, x in zip(cols, cw))
        lines = [head, "-" * len(head)]
        for a in self.nonterminals:
            cells = [str(self.table.get((a, t), "")).ljust(x) for t, x in zip(cols, cw)]
            lines.append(a.ljust(w) + " | " + " | ".join(cells))
        return "\n".join(lines)


# ------------------------------------------------------------------
# The HTML grammar over the lexer's 13 token types.
#
# Tag names travel inside TAG_OPEN / VOID_OPEN / END_TAG, so the grammar
# gives the nesting structure and the tree builder compares the names
# (a context-free grammar cannot relate the name in </x> to the one in <x>).
# VOID_OPEN is a separate token, which keeps the grammar LL(1): after
# <br ...> the parser knows from one token that no Content/END_TAG follows.
# ------------------------------------------------------------------
HTML_RULES = [
    ("Document",  ["Content", "EOF"]),
    ("Content",   ["Node", "Content"]),
    ("Content",   []),
    ("Node",      ["Element"]),
    ("Node",      ["TEXT"]),
    ("Node",      ["RAWTEXT"]),
    ("Node",      ["COMMENT"]),
    ("Node",      ["DOCTYPE"]),
    ("Element",   ["TAG_OPEN", "Attrs", "TagRest"]),
    ("Element",   ["VOID_OPEN", "Attrs", "VoidClose"]),
    ("TagRest",   ["TAG_END", "Content", "END_TAG"]),
    ("TagRest",   ["SELF_CLOSE"]),
    ("VoidClose", ["TAG_END"]),
    ("VoidClose", ["SELF_CLOSE"]),
    ("Attrs",     ["Attr", "Attrs"]),
    ("Attrs",     []),
    ("Attr",      ["ATTR_NAME", "AttrValue"]),
    ("AttrValue", ["EQ", "ATTR_VALUE"]),
    ("AttrValue", []),
]

HTML_GRAMMAR = Grammar("Document", HTML_RULES).check()


def _main() -> int:
    g = HTML_GRAMMAR
    print("Productions\n" + g.format_productions())
    print("\n" + g.format_first_follow())
    print("\nParse table (cell = production number)\n" + g.format_table())
    print("\n" + g.format_conflicts())
    return 0


if __name__ == "__main__":
    sys.exit(_main())
