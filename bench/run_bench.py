"""Benchmarks: our checker (DFA lexer + LL(1) parser + tree builder) vs html5lib.

    pip install -r bench/requirements.txt
    python bench/run_bench.py      # -> bench/results/results.json, *.csv
    python bench/make_charts.py    # -> bench/charts/*.png
"""

from __future__ import annotations

import csv
import gc
import json
import os
import platform
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import html5lib  # noqa: E402

import simple_driver  # noqa: E402
from lexer import tokenize  # noqa: E402
from ll1_parser import LL1Parser, check  # noqa: E402
from testgen import KINDS, generate, inject  # noqa: E402

OUT = os.path.join(HERE, "results")
SIZES = [100, 300, 1000, 3000, 10000, 30000, 60000]
REPEATS = 5
DOCS = 200
NEAR = 1  # an error "points at" a fault if it is within this many lines of it


def best_of(fn, k=REPEATS):
    """Best-of-k wall time, cyclic GC off (as timeit does), same for every system."""
    best = float("inf")
    for _ in range(k):
        gc.collect()
        gc.disable()
        try:
            t = time.perf_counter()
            fn()
            best = min(best, time.perf_counter() - t)
        finally:
            gc.enable()
    return best


def h5_errors(src):
    p = html5lib.HTMLParser(strict=False)
    p.parse(src)
    return [e[0][0] for e in p.errors]  # line of each error


def timing():
    rows = []
    parser = LL1Parser()
    for n in SIZES:
        src = generate(n, seed=n)
        tokens, lex_errors = tokenize(src)
        row = dict(
            elements=n, bytes=len(src.encode()), tokens=len(tokens),
            lex_s=best_of(lambda: tokenize(src)),
            parse_build_s=best_of(lambda: parser.parse(tokens, lex_errors)),
            ours_total_s=best_of(lambda: check(src)),
            simple_driver_s=best_of(lambda: simple_driver.check(src)),
            html5lib_s=best_of(lambda: html5lib.parse(src)),
        )
        rows.append(row)
        print(f"n={n:>6} {row['bytes']/1024:8.0f} KiB  ours {row['ours_total_s']*1e3:7.1f} ms "
              f"(lex {row['lex_s']*1e3:.1f}, LL(1)+tree {row['parse_build_s']*1e3:.1f})  "
              f"simple_driver {row['simple_driver_s']*1e3:7.1f} ms  "
              f"html5lib {row['html5lib_s']*1e3:7.1f} ms")
    return rows


def detection():
    valid = [generate(200, seed=10_000 + s) for s in range(DOCS)]
    rows = [dict(kind="valid (false positives)", level=None, detected_ours=sum(bool(check(v)[1]) for v in valid) / DOCS,
                 detected_html5lib=sum(bool(h5_errors(v)) for v in valid) / DOCS,
                 near_ours=None, near_html5lib=None, errors_per_doc_ours=None,
                 errors_per_doc_html5lib=None, n=DOCS)]
    for kind in KINDS:
        d_o = d_h = n_o = n_h = c_o = c_h = 0
        for s, base in enumerate(valid):
            bad, inj = inject(base, kind, seed=s)
            fault = inj.fault_lines
            eo = [e.line for e in check(bad)[1]]
            eh = h5_errors(bad)
            d_o += bool(eo); d_h += bool(eh)
            c_o += len(eo); c_h += len(eh)
            n_o += any(abs(l - f) <= NEAR for l in eo for f in fault)
            n_h += any(abs(l - f) <= NEAR for l in eh for f in fault)
        rows.append(dict(kind=kind, level=KINDS[kind][2], detected_ours=d_o / DOCS, detected_html5lib=d_h / DOCS,
                         near_ours=n_o / DOCS, near_html5lib=n_h / DOCS,
                         errors_per_doc_ours=c_o / DOCS, errors_per_doc_html5lib=c_h / DOCS,
                         n=DOCS))
        r = rows[-1]
        print(f"{kind:<24} detected {r['detected_ours']:5.0%} / {r['detected_html5lib']:5.0%}  "
              f"points at fault {r['near_ours']:5.0%} / {r['near_html5lib']:5.0%}  "
              f"errors per doc {r['errors_per_doc_ours']:.2f} / {r['errors_per_doc_html5lib']:.2f}"
              "   (ours / html5lib)")
    return rows


def save(name, rows):
    with open(os.path.join(OUT, name + ".csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    meta = dict(python=sys.version.split()[0], html5lib=html5lib.__version__,
                platform=platform.platform(), repeats=REPEATS, docs_per_kind=DOCS, near_lines=NEAR)
    print(meta)
    t, d = timing(), detection()
    save("timing", t)
    save("detection", d)
    with open(os.path.join(OUT, "results.json"), "w") as f:
        json.dump(dict(meta=meta, timing=t, detection=d), f, indent=2)
