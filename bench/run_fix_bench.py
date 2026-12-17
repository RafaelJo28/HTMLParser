"""Measure the fixer on the same injected-error corpus as run_bench.py.

    python bench/run_fix_bench.py      # -> bench/results/fix_results.json

For each of the 11 error kinds testgen.py can inject, on 200 generated pages:

* clean     the corrected file passes the checker with no errors
* restored  the corrected file is identical to the page before the fault
* edits     edits made per fault, split into safe and guess
* time      mean time of fix() per file
"""

from __future__ import annotations

import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from fixer import GUESS, SAFE, fix  # noqa: E402
from ll1_parser import check  # noqa: E402
from testgen import KINDS, generate, inject  # noqa: E402

DOCS = 200  # same pages and seeds as run_bench.detection()
OUT = os.path.join(HERE, "results")


def main() -> int:
    valid = [generate(200, seed=10_000 + s) for s in range(DOCS)]
    rows = []
    for kind in KINDS:
        clean = restored = edits = safe = guess = 0
        seconds = 0.0
        for s, base in enumerate(valid):
            bad, _ = inject(base, kind, seed=s)
            t0 = time.perf_counter()
            r = fix(bad)
            seconds += time.perf_counter() - t0
            clean += not r.remaining and not check(r.source)[1]
            restored += r.source == base
            edits += len(r.fixes)
            safe += sum(f.confidence == SAFE for f in r.fixes)
            guess += sum(f.confidence == GUESS for f in r.fixes)
        rows.append(dict(
            kind=kind, pages=DOCS,
            clean_pct=100 * clean / DOCS, restored_pct=100 * restored / DOCS,
            edits_per_fault=edits / DOCS, safe_edits=safe, guess_edits=guess,
            ms_per_file=1000 * seconds / DOCS,
        ))

    print(f"{'kind':<26}{'clean':>8}{'restored':>10}{'edits':>7}{'safe':>6}{'guess':>7}{'ms':>7}")
    for r in rows:
        print(f"{r['kind']:<26}{r['clean_pct']:>7.1f}%{r['restored_pct']:>9.1f}%"
              f"{r['edits_per_fault']:>7.2f}{r['safe_edits']:>6}{r['guess_edits']:>7}"
              f"{r['ms_per_file']:>7.1f}")
    total = len(rows) * DOCS
    print(f"\nall kinds: clean {sum(r['clean_pct'] for r in rows) / len(rows):.1f}%, "
          f"restored {sum(r['restored_pct'] for r in rows) / len(rows):.1f}% of {total} files")

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "fix_results.json"), "w") as f:
        json.dump(dict(docs_per_kind=DOCS, rows=rows), f, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
