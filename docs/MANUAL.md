# HTML Parser and Checker: program manual

This manual explains how to install the checker, run it on HTML files, read
its diagnostics, and use the developer tools: the token dump, the LL(1)
grammar and trace views, the test data generator, the tests and the
benchmarks. Every screenshot shows real output; regenerate them with
`python docs/make_screenshots.py`.

## 1. Installation

You need Python 3.10 or later. The checker itself uses only the standard
library.

```console
git clone https://github.com/RafaelJo28/HTMLParser.git
cd HTMLParser
python cli.py examples/valid.html
```

Optional packages:

| Package | Needed for |
|---|---|
| `pytest` | running the test suite |
| `html5lib`, `matplotlib` | the benchmarks and charts (`pip install -r bench/requirements.txt`) |
| `pillow` | regenerating these screenshots |

On Windows, use `py` in place of `python` if `python` is not on your PATH.

## 2. Checking a file

```console
python cli.py FILE [--tree] [--json] [--show-whitespace]
```

| Option | Effect |
|---|---|
| (none) | check the file and print diagnostics only |
| `--tree` | also print the document tree |
| `--json` | also print the tree as JSON |
| `--show-whitespace` | include whitespace-only text nodes in `--tree` output |

Diagnostics and the error count go to standard error; the tree and JSON go to
standard output, so `python cli.py page.html --json > tree.json` saves only
the JSON.

| Exit code | Meaning |
|---|---|
| 0 | no errors |
| 1 | the file has HTML errors |
| 2 | the file could not be read, or the arguments were invalid |

### A file without errors

![Checking a valid file with --tree](screenshots/01_check_valid.png)

Each tree line shows the node and its `line:column` position. Elements show
their attributes; text shows its first characters.

### A file with errors

![Checking a file with errors](screenshots/02_check_errors.png)

Each diagnostic reads `file:line:column: kind: message`, sorted by position.
The `kind` says which stage found the problem:

| Kind | Stage | Meaning |
|---|---|---|
| `unclosed-element` | tree builder | an element is never closed, or is closed implicitly by an outer end tag |
| `stray-end-tag` | tree builder | an end tag matches no open element |
| `void-end-tag` | tree builder | a void element such as `<br>` has an end tag |
| `duplicate-attribute` | tree builder | the same attribute appears twice in a tag (the first value is kept) |
| `duplicate-id` | tree builder | an id is used by two elements |
| `missing-gt`, `eof-in-tag` | lexer | a tag is not closed with `>` |
| `unterminated-attr-value` | lexer | a quoted attribute value is never closed |
| `missing-attr-value`, `bad-attr-name`, `bad-attr-value`, `missing-space`, `stray-slash` | lexer | malformed attributes |
| `bad-tag-name`, `bad-end-tag` | lexer | malformed tag names or end tags |
| `stray-lt` | lexer | a `<` that does not start a tag (treated as text) |
| `bad-charref` | lexer | an `&` that is not a valid character reference |
| `eof-in-comment`, `bad-comment`, `bogus-declaration` | lexer | malformed comments and `<!...>` declarations |
| `bad-doctype`, `eof-in-doctype` | lexer | anything other than `<!DOCTYPE html>` |
| `eof-in-rawtext` | lexer | `<script>` or `<style>` is never closed |
| `syntax-error` | LL(1) parser | a token order the grammar does not allow (rare: the lexer catches almost every case first) |

One mistake can cause several diagnostics. In the screenshot, the unclosed
quote on line 9 swallows the rest of the file, so `<img>`, `<body>` and
`<html>` are also reported as unclosed. Fix the first error in a region and
check again.

### JSON output

![JSON output](screenshots/03_json.png)

Every node has a `type` (`document`, `doctype`, `element`, `text`,
`rawtext`, `comment`), its `line` and `col`, and, where it applies, `name`,
`attrs`, `value` and `children`.

## 3. Developer tools

### Token dump (lexer)

```console
python lexer.py FILE
```

![Token dump](screenshots/04_tokens.png)

Prints every token with its type, value and position, followed by any lexer
errors.

### Grammar, FIRST/FOLLOW sets and parse table

```console
python grammar.py
```

![Grammar output](screenshots/05_grammar.png)

Prints the 19 productions, the FIRST and FOLLOW set of each nonterminal,
the parse table (each cell is a production number) and the result of the
LL(1) conflict check.

### Parser trace

```console
python ll1_parser.py FILE --trace         # every parser step
python ll1_parser.py FILE --parse-tree    # the concrete parse tree
python ll1_parser.py --grammar            # same as grammar.py
```

![Parser trace](screenshots/06_trace.png)

Each row shows the parser stack (top on the right), the lookahead token and
the action: a production that was expanded, a terminal that was matched, or
an error recovery step.

### Test data generator and error injector

```console
python testgen.py kinds
python testgen.py generate --elements 300 --seed 1 -o page.html
python testgen.py inject page.html --kind stray-end-tag --seed 2 -o bad.html
python testgen.py corpus out/ --docs 20 --elements 200
```

![Error kinds](screenshots/07_testgen_kinds.png)

`generate` writes a valid page of about the given number of elements; the
same seed always gives the same page. `inject` plants one error and prints,
on standard error, where it is and which diagnostic the checker should
report. `corpus` writes valid pages, one broken copy per error kind, and a
`manifest.json` that lists the expected diagnostics.

![Generating a page, injecting an error and checking it](screenshots/08_testgen_inject.png)

## 4. Tests

```console
pip install pytest
python -m pytest -q
```

![Test run](screenshots/09_tests.png)

| File | Covers |
|---|---|
| `test_lexer.py` | tokens, positions, raw text, character references, lexer errors |
| `test_tree.py` | tree building and the semantic checks |
| `test_output.py` | tree and JSON output |
| `test_cli.py` | the command line, exit codes |
| `test_grammar.py` | FIRST/FOLLOW, parse table, conflict detection |
| `test_ll1_parser.py` | parsing, recovery, trace mode, equivalence with the old driver |
| `test_testgen.py` | generated pages are valid; every injected error is reported where it was planted |

## 5. Benchmarks

```console
pip install -r bench/requirements.txt
python bench/run_bench.py
python bench/make_charts.py
```

This compares the checker with html5lib for speed and error detection. The
raw results go to `bench/results/`, the charts to `bench/charts/`, and the
analysis is in `bench/RESULTS.md`. A full run takes a few minutes.

## 6. Limitations

- The checker supports the subset described in the README, not all of HTML5.
  For example, HTML5 lets `</p>` and `</li>` be left out; this checker
  reports them as unclosed elements.
- Character references are checked but not decoded.
- One wrong end tag whose name matches an element higher up closes that
  element and reports everything in between as unclosed, so a single mistake
  can produce several diagnostics.
