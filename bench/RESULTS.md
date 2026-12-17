# Evaluation: our checker vs html5lib

The numbers come from `bench/results/results.json`. To reproduce them:
`pip install -r bench/requirements.txt && python bench/run_bench.py && python bench/make_charts.py`.

## Setup

- **Systems.**
  - *Our checker* is `ll1_parser.check()`: the DFA lexer, then the LL(1) parser, which drives the tree builder.
  - *simple_driver* uses the same lexer and tree builder with the earlier hand-written loop instead of the LL(1) parser. It shows what the LL(1) machinery costs.
  - *html5lib 1.1* is the reference HTML5 parser (`html5lib.parse`, default etree builder).
  - All three are pure Python 3.13 on the same machine.
- **Inputs** come from `testgen.py`. The generated pages contain a doctype, a head with meta, title, link and style, nested sections, paragraphs with inline markup, lists, forms, void elements, comments, a script, character references, and quoted, unquoted and boolean attributes. Every generated page has zero errors in both checkers (checked on 200 pages per run).
  - Timing uses pages with 100 to 60,000 elements (7 KiB to 3.7 MiB).
  - Error detection uses 200 pages of 200 elements. Each page receives one error of each of the 11 kinds `testgen.py` can inject.
- **Timing.** Each figure is the best of 5 runs, with Python's cyclic garbage collector turned off for every system, as `timeit` does by default. With GC on, CPython repeatedly scans the growing tree and the timings become superlinear.
- **"Points at the fault"** means at least one reported error is within 1 line of where the source was changed, or of the start tag of the element the change affects.

## 1. Speed (charts/1_time_vs_size.png, charts/2_stage_breakdown.png)

| Elements | Size | Tokens | Lexer | LL(1) + tree | **Ours total** | simple_driver | **html5lib** | Ours ÷ html5lib |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 100 | 7 KiB | 939 | 1.2 ms | 1.5 ms | 2.7 ms | 1.5 ms | 2.6 ms | 1.05 |
| 1,000 | 63 KiB | 9,022 | 11 ms | 15 ms | 26 ms | 14 ms | 22 ms | 1.17 |
| 10,000 | 630 KiB | 88,617 | 118 ms | 149 ms | 269 ms | 162 ms | 223 ms | 1.21 |
| 60,000 | 3.7 MiB | 537,591 | 726 ms | 909 ms | 1,644 ms | 960 ms | 1,357 ms | 1.21 |

- **Linear time.** All three systems have a slope of about 1 on the log-log plot. The LL(1) parser plus tree building costs a steady **1.6–1.7 µs per token** from 939 to 537,591 tokens. Each token causes a bounded number of table lookups and stack operations, with no backtracking.
- **Within 1.05–1.21× of html5lib.** On the largest page, lexing takes 726 ms and parsing with tree building takes 909 ms.
- **The LL(1) machinery costs 3.4–4.8× the hand-written loop** in the driver part of the pipeline: 909 ms against 960 − 726 = 234 ms. Every token is matched against grammar symbols on an explicit stack, and every ε-production is expanded and popped. In return, the grammar is the single specification of valid token order, and error recovery is systematic instead of ad hoc.
- **No recursion limit.** The stack is explicit, so 20,000 levels of nesting parse without problems.

## 2. The LL(1) parser against the old driver

On 40,000 random token sequences, the LL(1) parser built the same tree and reported the same lexer and tree-builder errors as the hand-written driver it replaced. The test suite repeats this check on every run.

The parser almost never reports a `syntax-error` of its own. The DFA lexer already turns every malformed tag into a lexer error plus a well-formed token stream, so the grammar's checks act as a second line of defence. Tests with hand-built token streams confirm that the parser reports such errors once and recovers (`test_own_syntax_error_*`).

Fuzzing found one recovery bug. With plain FOLLOW-set panic mode, `<div class=x<p>` skipped the `<p>`, because `TAG_OPEN` is not in FOLLOW(Attrs). The fix follows Aho et al. §4.4.5: pop the nonterminal instead of skipping the token whenever a symbol lower on the stack can accept the token.

## 3. Error detection (charts/3–5)

There were 200 pages per kind.

| Error kind | Found by | Detected (ours / html5lib) | Points at fault | Errors per fault |
|---|---|---:|---:|---:|
| none: valid pages (false positives) | – | 0% / 0% | – | – |
| drop an end tag | tree | 100% / 74% | 100% / 52% | 1.0 / 2.8 |
| stray end tag | tree | 100% / 100% | 100% / 100% | 1.0 / 1.0 |
| mismatched end tag | tree | 100% / 100% | 100% / 99% | 2.0 / 3.5 |
| void end tag (`</br>`) | tree | 100% / 100% | 100% / 100% | 1.0 / 1.0 |
| duplicate attribute | tree | 100% / 100% | 100% / 100% | 1.0 / 1.0 |
| duplicate id | tree | 100% / 0% | 100% / 0% | 1.0 / 0 |
| missing `>` | lexer | 100% / 100% | 100% / 100% | 1.8 / 2.8 |
| unterminated attribute value | lexer | 100% / 100% | 100% / 0% | 6.0 / 2.0 |
| bare `&` | lexer | 100% / 0% | 100% / 0% | 1.0 / 0 |
| bare `<` | lexer | 100% / 100% | 100% / 100% | 1.0 / 1.0 |
| unterminated comment | lexer | 100% / 100% | 100% / 0% | 7.0 / 2.0 |

What this shows:

1. **Our checker found every injected error, pointed at it every time, and produced no false positives.**
2. **html5lib's gaps reflect the HTML5 standard, not bugs.** HTML5 allows `</p>` and `</li>` to be omitted. html5lib reported none of the 25 dropped `</p>` tags or 27 dropped `</li>` tags, and every other dropped end tag. A bare `&` followed by a space is not a parse error in HTML5. Duplicate ids are a conformance rule, which a parser like html5lib does not check. Our checker applies the stricter rules of its supported subset.
3. **Our checker is more precise for missing end tags.** It reports one `unclosed-element` at the element's own start tag. html5lib reports the imbalance later, where it notices it, and averages 2.8 errors per fault.
4. **Unterminated quotes and comments cascade in our checker.** The lexer correctly reports the fault at its location. But the unclosed quote or comment swallows the rest of the page, so every element that was open there is also reported as unclosed (6–7 errors). html5lib reports the end-of-file error and stops (2 errors, both at the end of the page).
5. **A wrong end tag whose name matches an element higher up also cascades.** `TreeBuilder.on_end` closes everything above the match and reports it as unclosed. When the element's real end tag arrives, it becomes a stray end tag. The mismatched-end-tag rows show this: 2.0 errors per fault. In hand-written pages with deep nesting it can be more. html5lib's "any other end tag" rule ignores such a tag when a block-level element sits in between, which keeps the damage local. Adopting that rule is the most useful next improvement to the tree builder.

## 4. Correcting the faults (`cli.py --fix`)

`bench/run_fix_bench.py` runs the fixer on the same 2,200 files as section 3
(200 pages × 11 injected faults) and writes `bench/results/fix_results.json`.

| Error kind | Passes the checker after `--fix` | Identical to the page before the fault | Edits per fault | Safe / guess edits |
|---|---:|---:|---:|---:|
| drop an end tag | 100% | 11.5% | 1.01 | 202 / 0 |
| stray end tag | 100% | 100.0% | 1.00 | 200 / 0 |
| mismatched end tag | 100% | 93.5% | 1.07 | 28 / 187 |
| void end tag (`</br>`) | 100% | 100.0% | 1.00 | 200 / 0 |
| duplicate attribute | 100% | 100.0% | 1.00 | 200 / 0 |
| duplicate id | 100% | 0.0% | 1.00 | 0 / 200 |
| missing `>` | 100% | 18.5% | 1.81 | 363 / 0 |
| unterminated attribute value | 100% | 100.0% | 1.00 | 0 / 200 |
| bare `&` | 100% | 0.0% | 1.03 | 207 / 0 |
| bare `<` | 100% | 0.0% | 1.03 | 207 / 0 |
| unterminated comment | 100% | 99.0% | 1.00 | 0 / 200 |

What this shows:

1. **Every corrected file passes the checker.** That is what the fixer is built to guarantee: it re-runs the checker after each round of edits and stops when no errors are left.
2. **About one edit per fault.** Cascades do not turn into extra edits. An unterminated quote or comment produced 6–7 diagnostics in section 3 and one edit here, because the consequences disappear once the cause is fixed.
3. **Passing the checker is not the same as getting the original page back.** Over all kinds, 57% of the files come back identical to the page before the fault.
   - Stray and void end tags, duplicate attributes, unterminated quotes and comments are restored (99–100%).
   - A dropped end tag is restored 11.5% of the time. The fixer puts the end tag where the checker closed the element, which is just before the parent's end tag. The author usually left it out earlier, before the next sibling. Deciding that needs HTML's content rules (a `<p>` cannot contain another `<p>`), which this checker does not have.
   - A missing `>` is restored 18.5% of the time. When text follows the tag, the lexer reads the words as attribute names, and the `>` goes after them.
   - A bare `&` or `<` becomes `&amp;` or `&lt;`, and a duplicate id gets a new name. These are corrections, but they can never equal the original, so they score 0% by construction.
4. **Cost.** A 200-element page (about 14 KiB) takes 12 ms to fix: one check to find the errors and one or two more to confirm the result.

The fixer changes text only where it reports an edit, and it never writes to the input file.

## Threats to validity

- The pages are generated. They cover the supported subset but not the variety of real websites.
- Each page has one injected fault. With several faults close together, the cascades in points 4 and 5 can overlap.
- The figures come from one machine and are best-of-5 measurements. Absolute times vary between machines, but the ratios and slopes are what matter.
- The fixer's figures measure single injected faults on generated pages. "Identical to the original" is a strict measure; a file that differs may still be what the author wanted.
