# HTML Parser and Checker: program manual

This manual explains how to install the checker, run it on HTML files, read
its diagnostics, write a corrected copy, and use the developer tools: the token dump, the LL(1)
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

## 3. Correcting a file

```console
python cli.py FILE --fix [-o OUT] [--diff]
```

| Option | Effect |
|---|---|
| `--fix` | print a corrected copy of the file on standard output |
| `-o OUT` | write the corrected copy to `OUT` instead (`OUT` must not be the input file) |
| `--diff` | print a unified diff of the changes instead of the whole file |

The input file is never changed. The diagnostics are printed as usual,
followed by one line per edit and a summary:

```console
$ python cli.py examples/broken.html --fix --diff
...
examples/broken.html:5:5: fixed (safe) unclosed-element: inserted </p>
examples/broken.html:5:18: fixed (safe) duplicate-attribute: removed repeated class="b"
examples/broken.html:7:9: fixed (guess) duplicate-id: renamed id "main" to "main-2"
examples/broken.html:8:7: fixed (safe) void-end-tag: removed </br>
examples/broken.html:9:24: fixed (guess) unterminated-attr-value: closed the quote with "
8 error(s) found, 5 edit(s) made (3 safe, 2 guess), 0 error(s) left
--- examples/broken.html
+++ examples/broken.html (fixed)
@@ -2,10 +2,10 @@
 <html>
 <body>
   <div id="main">
-    <p class="a" class="b">Duplicate attribute
+    <p class="a">Duplicate attribute</p>
   </div>
-  <span id="main">Duplicate id</span>
-  <br></br>
-  <img src="x.png" alt="unterminated>
+  <span id="main-2">Duplicate id</span>
+  <br>
+  <img src="x.png" alt="unterminated">
 </body>
 </html>
```

The summary counts three different things. Eight errors were found, but
three of them were consequences of the unclosed quote on line 9, so five
edits were enough.

### How it works

Each diagnostic is turned into one small edit on the text. The edits are
applied and the checker runs again; this repeats until no errors are left.
Some errors make the lexer lose the rest of the file (an unclosed quote or
comment, end of file inside a tag). In that case only the edits up to that
error are applied in that round, and the rest of the file is checked afresh
in the next one.

Everything outside the edits stays exactly as written, including line
endings, spacing and the contents of `<script>`, `<style>` and comments.

### Safe and guess

| Label | Meaning |
|---|---|
| `safe` | The edit writes down the repair the checker had already assumed. The corrected file has the same elements, attributes and nesting as the tree printed for the broken file. |
| `guess` | The checker's assumption could not be used as a fix, or there was none, so the fixer chose. Look at these. |

The fixer does not delete content to make an error go away. It removes only
the faulty markup itself: a stray end tag, a repeated attribute, a stray
character.

### What each error becomes

| Error | Edit | Label |
|---|---|---|
| `unclosed-element` | insert the end tag where the checker closed the element | safe |
| `stray-end-tag` | remove it; if the innermost open element is itself never closed, rename the tag to close that element (`<em>a</span>` becomes `<em>a</em>`) | safe; guess for the rename |
| `void-end-tag` | remove it | safe |
| `duplicate-attribute` | remove the repeated attribute | safe |
| `duplicate-id` | rename the later id to `value-2`, `value-3`, ... | guess |
| `missing-gt`, `eof-in-tag` | insert `>` | safe |
| `missing-space` | insert a space | safe |
| `missing-attr-value` | remove the `=` | safe |
| `bad-attr-name`, `stray-slash` | remove the stray character, or make it a space when it sits between two names | safe |
| `bad-attr-value` | put the value in quotes | safe |
| `stray-lt`, `bad-charref` | write `&lt;` or `&amp;` | safe |
| `bad-end-tag` | remove `</>`; remove extra text after the name; or insert `>` after the name when the tag runs into the next line or tag | safe; guess for the last case |
| `bad-tag-name` | drop the invalid characters from the name | guess |
| `bogus-declaration` | rewrite `<!x>` as the comment `<!--x-->` | safe; guess if it has no `>` |
| `bad-comment` | split each `--` inside the comment | safe |
| `eof-in-comment` | insert `-->` before the next `<` on the line, or at the end of the line | guess |
| `unterminated-attr-value` | insert the closing quote before the next `>` on the line, or at the end of the line | guess |
| `bad-doctype` | replace it with `<!DOCTYPE html>` | guess |
| `eof-in-doctype` | insert `>` | safe at end of file, otherwise guess |
| `eof-in-rawtext` | append `</script>` or `</style>` | safe |
| `syntax-error` | no rule; listed as "not fixed" | |

An unclosed quote is also recognised when a later quote happens to close it,
as in `<a href="x>text</a> <b class="y">`. The checker reports this as
malformed attributes further on; the fixer closes the quote before the `>`.

### Limits

- A corrected file passes this checker. It is not always the file the author
  meant. An end tag for an unclosed element goes where the checker closed
  the element, which can be later than where the author left it out.
  `bench/RESULTS.md`, section 4, has the measured figures.
- The fixer works on the same HTML subset as the checker.
- It does not touch JavaScript or CSS.

## 4. Developer tools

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

## 5. Tests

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
| `test_cli.py` | the command line, exit codes, `--fix` options |
| `test_fixer.py` | one case per fix rule; injected faults are fixed; valid files are unchanged; random input always ends without errors |
| `test_grammar.py` | FIRST/FOLLOW, parse table, conflict detection |
| `test_ll1_parser.py` | parsing, recovery, trace mode, equivalence with the old driver |
| `test_testgen.py` | generated pages are valid; every injected error is reported where it was planted |

## 6. Benchmarks

```console
pip install -r bench/requirements.txt
python bench/run_bench.py
python bench/make_charts.py
```

This compares the checker with html5lib for speed and error detection. The
raw results go to `bench/results/`, the charts to `bench/charts/`, and the
analysis is in `bench/RESULTS.md`. A full run takes a few minutes.
`python bench/run_fix_bench.py` measures `--fix` on the same injected faults.

## 7. Limitations

- The checker supports the subset described in the README, not all of HTML5.
  For example, HTML5 lets `</p>` and `</li>` be left out; this checker
  reports them as unclosed elements.
- Character references are checked but not decoded.
- One wrong end tag whose name matches an element higher up closes that
  element and reports everything in between as unclosed, so a single mistake
  can produce several diagnostics.
- `--fix` has its own limits; see the end of section 3.
