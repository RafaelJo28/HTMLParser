"""Draw the benchmark charts from bench/results/results.json into bench/charts/."""

from __future__ import annotations

import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
R = json.load(open(os.path.join(HERE, "results", "results.json")))
OUT = os.path.join(HERE, "charts")
OURS, H5, BASE = "#257de0", "#f47230", "#00b894"  # categorical slots 1-3
INK, INK2, GRID = "#1f1f1f", "#6b6b6b", "#e6e6e6"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": INK2, "axes.labelcolor": INK,
                     "xtick.color": INK2, "ytick.color": INK2, "axes.spines.top": False,
                     "axes.spines.right": False, "figure.dpi": 150})


def save(fig, ax, name, title, grid="y"):
    ax.set_title(title, loc="left", color=INK, fontsize=11, fontweight="bold")
    ax.grid(axis=grid, color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, name))
    plt.close(fig)


def grouped(rows, ko, kh, name, title, ylabel, pct=True, ymax=None):
    fig, ax = plt.subplots(figsize=(11, 4.4))
    x = range(len(rows))
    w = 0.38
    scale = 100 if pct else 1
    for off, key, col, lab in ((-w / 2 - .01, ko, OURS, "Our checker"),
                               (w / 2 + .01, kh, H5, "html5lib 1.1")):
        bars = ax.bar([i + off for i in x], [r[key] * scale for r in rows], w, color=col, label=lab)
        for b in bars:
            v = b.get_height()
            ax.text(b.get_x() + b.get_width() / 2, v + (ymax or 100) * 0.015,
                    f"{v:.0f}%" if pct else f"{v:.1f}", ha="center", color=INK, fontsize=8)
    ax.set_xticks(list(x))
    ax.set_xticklabels([r["kind"].replace("-", " ") + f"\n({r['level']})" for r in rows],
                       fontsize=8, rotation=35, ha="right", rotation_mode="anchor")
    ax.set_ylim(0, ymax or 112)
    ax.set_ylabel(ylabel)
    ax.legend(frameon=False, loc="lower right", ncol=2, bbox_to_anchor=(1, 1.0))
    save(fig, ax, name, title)


def main():
    os.makedirs(OUT, exist_ok=True)
    t = R["timing"]
    kb = [r["bytes"] / 1024 for r in t]

    # 1. time vs size
    fig, ax = plt.subplots(figsize=(7, 4.2))
    for key, col, lab in (("ours_total_s", OURS, "Our checker (DFA lexer + LL(1) parser + tree)"),
                          ("html5lib_s", H5, "html5lib 1.1"),
                          ("simple_driver_s", BASE, "Same lexer + tree, simple loop instead of LL(1)")):
        ax.plot(kb, [r[key] * 1e3 for r in t], color=col, lw=2, marker="o", ms=5, label=lab)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Input size (KiB, log scale)")
    ax.set_ylabel("Time, best of 5 (ms, log scale)")
    ax.legend(frameon=False, loc="upper left", fontsize=9)
    save(fig, ax, "1_time_vs_size.png", "Checking time grows linearly with input size")

    # 2. where the time goes on the largest input
    big = t[-1]
    stages = [("DFA lexer", big["lex_s"]), ("LL(1) parse + tree building", big["parse_build_s"])]
    fig, ax = plt.subplots(figsize=(7, 2.3))
    ys = list(range(len(stages)))[::-1]
    ax.barh(ys, [v * 1e3 for _, v in stages], color=OURS, height=0.5)
    for y, (_, v) in zip(ys, stages):
        ax.text(v * 1e3 + 12, y, f"{v * 1e3:.0f} ms", va="center", color=INK, fontsize=9)
    ax.set_yticks(ys)
    ax.set_yticklabels([s for s, _ in stages])
    ax.set_xlim(0, max(v for _, v in stages) * 1e3 * 1.18)
    ax.set_xlabel(f"Time (ms) on {big['bytes'] / 1048576:.1f} MiB, {big['tokens']:,} tokens")
    save(fig, ax, "2_stage_breakdown.png", "Where the time goes (largest input)", grid="x")

    d = [r for r in R["detection"] if r["near_ours"] is not None]
    n = d[0]["n"]
    grouped(d, "detected_ours", "detected_html5lib", "3_detection.png",
            "Share of injected errors detected", f"% of {n} documents")
    grouped(d, "near_ours", "near_html5lib", "4_localisation.png",
            "Share where an error points within "
            f"{R['meta']['near_lines']} line{'s' if R['meta']['near_lines'] != 1 else ''} of the fault",
            f"% of {n} documents")
    top = max(max(r["errors_per_doc_ours"], r["errors_per_doc_html5lib"]) for r in d)
    grouped(d, "errors_per_doc_ours", "errors_per_doc_html5lib", "5_errors_per_fault.png",
            "Errors reported for one injected fault (lower = less cascade)",
            "Mean errors per document", pct=False, ymax=top * 1.15)
    print("charts written to", OUT)


if __name__ == "__main__":
    main()
