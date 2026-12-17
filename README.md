# HTML Parser and Checker

A small Python tool that tokenizes an HTML subset, builds a document tree, and
reports lexer and structural errors. It is intended as a course project, not as
a browser engine or a complete HTML conformance checker.

## Requirements

- Python 3.10 or later
- `pytest` to run the test suite

The checker itself uses only the Python standard library.

## Usage

Check an HTML file and print its tree:

```console
python cli.py page.html --tree
```

Try it on the samples: `python cli.py examples/valid.html --tree` and
`python cli.py examples/broken.html`. See `docs/MANUAL.md` for the full manual.

Print the tree as JSON:

```console
python cli.py page.html --json
```

Show whitespace-only text nodes in the formatted tree:

```console
python cli.py page.html --tree --show-whitespace
```

The CLI writes diagnostics and the error summary to standard error. The tree
and/or JSON output goes to standard output. Without `--tree` or `--json`, it
checks the file and prints diagnostics without printing the tree.

Exit codes:

- `0`: no errors
- `1`: HTML errors were reported
- `2`: the input file could not be read or command-line arguments were invalid

Write a corrected copy of a file:

```console
python cli.py page.html --fix                 # corrected HTML on standard output
python cli.py page.html --fix -o fixed.html   # ... or in a new file
python cli.py page.html --fix --diff          # only what would change
```

`--fix` turns each diagnostic into a small text edit, applies the edits and
checks the result again until no errors are left. Each edit is listed with
its position and labelled `safe` (it writes down the repair the checker had
already assumed) or `guess` (the fixer had to choose, for example where an
unclosed quote ends). The input file is never changed. See section 3 of
`docs/MANUAL.md` for the rules.

You can also run the lexer on its own to print tokens:

```console
python lexer.py page.html
```

## Supported subset

- Start tags, end tags, attributes, quoted and unquoted attribute values
- Void elements, self-closing tags, comments, and `<!DOCTYPE html>`
- Raw text in `<script>` and `<style>` elements
- Basic named, decimal, and hexadecimal character references (kept as text;
  they are not decoded)
- Error reporting for malformed markup, unclosed elements, stray end tags,
  duplicate attributes, and duplicate non-empty IDs

The checker covers the implemented subset only and should not be treated as
full HTML5 parsing or validation.

## LL(1) parser

`cli.py` checks files with the table-driven LL(1) parser in `ll1_parser.py`.
The grammar, FIRST/FOLLOW sets and parse table are computed in `grammar.py`,
and the parse table is checked for LL(1) conflicts on import.

```console
python grammar.py                          # productions, FIRST/FOLLOW, parse table
python ll1_parser.py page.html --trace     # every parser step: stack, lookahead, action
python ll1_parser.py page.html --parse-tree
```

Errors are reported at three levels. The lexer reports malformed characters
and tags. The parser reports token orders the grammar does not allow, using
panic-mode recovery on FIRST/FOLLOW sets. The tree builder reports unclosed
elements, stray and void end tags, and duplicate attributes and ids.

## Test data generator and error injector

```console
python testgen.py generate --elements 300 --seed 1 -o page.html
python testgen.py inject page.html --kind stray-end-tag -o bad.html
python testgen.py corpus out/ --docs 20
python testgen.py kinds
```

`generate` writes valid pages; the same seed gives the same page. `inject`
plants one of 11 error kinds and reports where it is and which diagnostic to
expect. `corpus` writes a folder of valid and broken pages with a
`manifest.json` of the expected diagnostics.

## Benchmarks

```console
pip install -r bench/requirements.txt
python bench/run_bench.py && python bench/make_charts.py
```

This compares the checker with html5lib for speed and error detection. The
results and charts go to `bench/results/` and `bench/charts/`, and the analysis
is in `bench/RESULTS.md`. `python bench/run_fix_bench.py` measures `--fix` on
the same injected faults.

## Project files

- `lexer.py` — DFA-based tokenizer and lexer diagnostics
- `grammar.py` — LL(1) grammar, FIRST/FOLLOW sets, parse table and conflict check
- `ll1_parser.py` — stack parser with panic-mode recovery and trace mode; drives the tree builder
- `simple_driver.py` — the earlier hand-written driver, kept as a test and benchmark baseline
- `testgen.py` — test data generator and error injector
- `bench/` — html5lib benchmarks, charts and results analysis
- `docs/MANUAL.md` — program manual with screenshots (`docs/make_screenshots.py` regenerates them)
- `examples/` — a valid and a broken sample page
- `fixer.py` — `--fix`: turns diagnostics into text edits and re-checks
- `tree.py` — document nodes and structural checks
- `output.py` — formatted tree and JSON serialization
- `cli.py` — command-line interface
- `test_*.py` — lexer, grammar, parser, tree, fixer, output, and CLI tests

## Tests

Run the test suite from the project directory:

```console
python -m pytest -q
```
