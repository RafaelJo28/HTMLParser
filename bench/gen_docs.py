"""Document generator and error injector for the benchmarks (stand-in).

The project plan gives the test data generator and error injector to the
tooling side. Until that exists, this module provides the two functions the
benchmark needs; a replacement only has to keep the same signatures:

    generate(n_elements, seed) -> str
    inject(src, kind, seed)    -> (bad_src, fault_lines)

fault_lines are the lines a checker may reasonably point at: where the text
was changed and, for end-tag faults, where the affected element starts.
"""
import random, re

CONTAINERS = ["div", "section", "article", "span", "em", "strong"]
VOIDS = ["br", "hr", "img", "input"]
WORDS = "lorem ipsum dolor sit amet consectetur adipiscing elit sed do".split()


def generate(n_elements, seed=0, max_depth=12):
    rnd = random.Random(seed)
    out, count, uid = [], 0, 0

    def text():
        return " ".join(rnd.choice(WORDS) for _ in range(rnd.randint(1, 8)))

    def element(depth, ind):
        nonlocal count, uid
        count += 1; uid += 1
        r = rnd.random()
        if r < 0.15:
            v = rnd.choice(VOIDS)
            attrs = f' src="i{uid}.png" alt="x"' if v == "img" else (f' name="f{uid}" value="v"' if v == "input" else "")
            out.append(f"{ind}<{v}{attrs}>\n"); return
        if r < 0.20:
            out.append(f"{ind}<!-- note {uid} -->\n"); return
        tag = rnd.choice(CONTAINERS)
        attrs = f' id="e{uid}"' + (f' class="c{rnd.randint(1,9)}"' if rnd.random() < .5 else "")
        out.append(f"{ind}<{tag}{attrs}>{text()}\n")
        kids = rnd.randint(0, 4) if depth < max_depth else 0
        for _ in range(kids):
            if count >= n_elements: break
            element(depth + 1, ind + " ")
        out.append(f"{ind}</{tag}>\n")

    while count < n_elements:
        element(0, " ")
    return ("<!DOCTYPE html>\n<html>\n<head><title>bench</title></head>\n<body>\n"
            + "".join(out) + "</body>\n</html>\n")


_end = re.compile(r"</(div|section|article|span|em|strong)>")
_start = re.compile(r"<(div|section|article|span|em|strong) id=\"e\d+\"[^>]*>")

KINDS = {
    # kind: (description, is it a syntax error in our grammar?)
    "drop_end_tag":     ("remove one end tag", True),
    "stray_end_tag":    ("insert an end tag with no matching start", True),
    "unclosed_start":   ("delete the '>' of a start tag", True),
    "mismatched_end":   ("rename one end tag (</div> -> </span>)", False),
    "duplicate_attr":   ("repeat an attribute in one tag", False),
}


def _line(src, idx):
    return src.count("\n", 0, idx) + 1


def _start_of(src, end_m):
    """Start index of the element closed by end-tag match `end_m` (src is balanced)."""
    depth = 0
    for m in reversed(list(re.finditer(r"</?(div|section|article|span|em|strong)\b[^>]*>",
                                       src[:end_m.start()]))):
        if m.group().startswith("</"):
            depth += 1
        elif depth == 0:
            return m.start()
        else:
            depth -= 1
    return end_m.start()


def inject(src, kind, seed=0):
    bad = _inject(src, kind, seed)
    k = next(i for i, (a, b) in enumerate(zip(src, bad)) if a != b)
    lines = {_line(bad, k)}
    if kind in ("drop_end_tag", "mismatched_end"):
        m = next(m for m in _end.finditer(src) if m.end() > k)
        lines.add(_line(src, _start_of(src, m)))
    return bad, lines


def _inject(src, kind, seed=0):
    rnd = random.Random(seed)
    if kind == "drop_end_tag":
        m = rnd.choice(list(_end.finditer(src)))
        return src[:m.start()] + src[m.end():]
    if kind == "stray_end_tag":
        m = rnd.choice(list(_end.finditer(src)))
        return src[:m.end()] + "</strong>" + src[m.end():] if m.group(1) != "strong" \
            else src[:m.end()] + "</section>" + src[m.end():]
    if kind == "unclosed_start":
        m = rnd.choice(list(_start.finditer(src)))
        return src[:m.end() - 1] + " " + src[m.end():]
    if kind == "mismatched_end":
        m = rnd.choice(list(_end.finditer(src)))
        other = "span" if m.group(1) != "span" else "div"
        return src[:m.start()] + f"</{other}>" + src[m.end():]
    if kind == "duplicate_attr":
        m = rnd.choice(list(_start.finditer(src)))
        tag = m.group()
        return src[:m.start()] + tag[:-1] + ' id="dup">' + src[m.end():]
    raise ValueError(kind)
