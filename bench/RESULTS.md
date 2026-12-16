# Evaluation: our checker vs html5lib

*Draft of the report's evaluation section (parser side). The numbers come from
`bench/results/results.json`. To reproduce them:
`pip install -r bench/requirements.txt && python bench/run_bench.py && python bench/make_charts.py`.*

## Setup

- **Systems.**
  - *Our checker* is `ll1_parser.check()`: the DFA lexer, then the LL(1) parser, which drives the tree builder.
  - *simple_driver* uses the same lexer and tree builder with the old hand-written loop instead of the LL(1) parser. It isolates what the LL(1) machinery costs.
  - *html5lib 1.1* is the reference HTML5 parser (`html5lib.parse`, default etree builder).
  - All three are pure Python 3.13 on the same machine.
- **Inputs** (`bench/gen_docs.py`).
  - For timing: synthetic documents with 100 to 60,000 elements (7 KiB to 4.2 MiB). They contain nested containers, void elements, attributes and comments inside a valid `<!DOCTYPE html><html><head>…<body>` skeleton.
  - For error detection: 200 valid 200-element documents, each injected with one error of each of five kinds.
- **Timing.** Each figure is the best of 5 runs, with Python's cyclic garbage collector turned off for every system, as `timeit` does by default. With GC on, CPython repeatedly scans the growing tree, which makes large inputs look superlinear and mixes allocator noise into the comparison.

## 1. Speed (charts/1_time_vs_size.png, charts/2_stage_breakdown.png)

| Elements | Size | Tokens | Lexer | LL(1) + tree | **Ours total** | simple_driver | **html5lib** | Ours ÷ html5lib |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 100 | 7 KiB | 905 | 1.2 ms | 1.4 ms | 2.6 ms | 1.5 ms | 2.1 ms | 1.24 |
| 1,000 | 69 KiB | 8,656 | 11 ms | 14 ms | 26 ms | 15 ms | 20 ms | 1.28 |
| 10,000 | 704 KiB | 86,054 | 123 ms | 139 ms | 265 ms | 161 ms | 198 ms | 1.34 |
| 60,000 | 4.2 MiB | 515,767 | 740 ms | 829 ms | 1,588 ms | 982 ms | 1,194 ms | 1.33 |

- **Linear time.** All three systems have a slope of about 1 on the log-log plot. The LL(1) parser plus tree building costs a steady **1.5–1.6 µs per token** from 900 to 516,000 tokens. That is what predictive parsing should give: each token causes a bounded number of table lookups and stack operations, with no backtracking.
- **Within 1.24–1.34× of html5lib.** Lexing and parsing take about the same time (740 ms and 829 ms on the largest input). html5lib does more work per token (the full HTML5 tree-construction algorithm), but it has been optimised for years.
- **The LL(1) machinery costs about 3.4–4.7× the hand-written loop** in the driver part of the pipeline (829 ms vs 982 − 740 = 242 ms). Every token is matched against grammar symbols on an explicit stack, and every ε-production is expanded and popped. In exchange, the grammar is the single specification of valid token order, and recovery is systematic instead of ad hoc. Overall, the checker is 1.6× slower than the stand-in driver.
- **No recursion limit.** Because the stack is explicit, 20,000 levels of nesting parse without problems (`test_deep_nesting_has_no_recursion_limit`). A recursive-descent parser in CPython fails at about 1,000 levels.

## 2. Correctness against the old driver

`test_same_tree_and_errors_as_simple_driver` and a 40,000-input fuzz run check two things for random token soup (tags, stray `<`, broken attributes, comments, script, doctypes): the LL(1) parser builds **exactly the same tree** and reports **exactly the same lexer and tree-builder errors** as `simple_driver`. There were 0 mismatches, so swapping the parser into `cli.py` changed no output, and all 115 existing tests still pass.

During fuzzing, a recovery bug showed up. With plain FOLLOW-set panic mode, `<div class=x<p>` skipped the `<p>`, because `TAG_OPEN` is not in FOLLOW(Attrs). The fix is the refinement in Aho et al. §4.4.5: pop instead of skip when any symbol lower on the stack can accept the token.

The LL(1) parser **never needed to report a syntax error of its own** on those 40,000 inputs. The DFA lexer already turns every malformed tag into a lexer error and a well-formed token stream, so the parser's own errors are a safety net. Tests with hand-built token streams show that it reports and recovers from errors correctly (`test_own_syntax_error_*`, `test_no_cascade_after_one_error`).

## 3. Error detection (charts/3–5)

There were 200 documents per kind. "Points at fault" means at least one reported error lies within 2 lines of the change or of the start tag of the affected element.

| Error kind | Detected (ours / html5lib) | Points at fault | Errors per fault |
|---|---:|---:|---:|
| none: valid docs (false positives) | 0% / 0% | – | – |
| drop an end tag | 100% / 100% | **92%** / 50% | **1.0** / 4.5 |
| stray end tag | 100% / 100% | 55% / **88%** | 11.0 / **5.0** |
| unclosed start tag (`<div` with no `>`) | 100% / 100% | 100% / 100% | **1.8** / 6.8 |
| mismatched end tag (`</div>` → `</span>`) | 100% / 100% | 100% / 100% | 12.0 / **6.1** |
| duplicate attribute | 100% / 100% | 100% / 100% | 1.0 / 1.0 |

What this shows:

1. **Both systems detect every injected error and produce no false positives.**
2. **Missing end tags and unclosed start tags: our checker is more precise.** It reports exactly one `unclosed-element`, at the element's own start tag. html5lib reports the imbalance where it notices it, which is within 2 lines of the fault only half the time, and averages 4.5 errors per fault.
3. **Stray and mismatched end tags: html5lib is better, and the cause is the tree builder's policy, not the parser.** When an end tag names an element further up the open-element stack, `TreeBuilder.on_end` closes everything above it. The real end tags of those elements then all become `stray-end-tag` errors, so one fault turns into about 11–12 errors, and the first message is often far from the fault. Example: `<div><strong><div><em>x</em></strong></div></strong></div>` gives 3 errors for a single wrong `</strong>`.
   *Suggestion for the tree builder:* treat an end tag as stray when its name doesn't match the current element and a non-matching "block" element sits between it and the match. html5lib's "any other end tag" rule works this way. Alternatively, collapse consecutive stray end tags into one message.
4. **Name-level faults are handled where they belong.** Mismatched names, duplicate attributes and ids, and void end tags are all 100% detected, by the tree builder. A context-free grammar can't compare the name in `</x>` with the name in `<x>`, so the grammar only describes nesting and passes names to the semantic checks.

## Threats to validity

- The documents are synthetic, with one fault each. Real pages contain implied end tags (`<li>`, `<p>`), which html5lib handles by specification and our checker reports as unclosed elements.
- The generator and injector in `bench/gen_docs.py` are stand-ins for the planned tooling. Results should be re-run with the final versions.
- The figures come from one machine and are best-of-5 measurements. Absolute times vary between machines, but the ratios and slopes are what matter.
