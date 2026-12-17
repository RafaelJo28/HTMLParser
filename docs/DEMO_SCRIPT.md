# Demo video script (about 7 minutes)

Record in a terminal at a large font size (16–18 pt), from the repository
folder. Run `python docs/make_screenshots.py` once beforehand if you want
the same output as the manual. Say the narration in your own words.

| # | Time | Show | Say |
|---|---|---|---|
| 1 | 0:00 | The README on GitHub | What the project is: a checker for an HTML subset built from a DFA lexer, an LL(1) parser and a tree builder; who did which part. |
| 2 | 0:30 | `python cli.py examples/valid.html --tree` | A clean page: "no errors" and the tree with a `line:column` on every node. |
| 3 | 1:00 | `python cli.py examples/broken.html` | Walk through the diagnostics: duplicate attribute, duplicate id, `</br>`, the unclosed `<p>`, and how the unclosed quote on line 9 swallows the rest of the file. |
| 3b | 1:45 | `python cli.py examples/broken.html --fix --diff`, then `python cli.py examples/broken.html --fix -o fixed.html` and `python cli.py fixed.html` | Each diagnostic becomes an edit; five edits answer eight errors because three were consequences of the unclosed quote. Point out the `safe` and `guess` labels, that the original file is untouched, and that the corrected copy has no errors. |
| 4 | 2:15 | `python cli.py examples/valid.html --json` | The JSON export, for other tools. |
| 5 | 2:35 | `python lexer.py examples/valid.html` | The tokens the DFA produces, with positions; the script content is one RAWTEXT token. |
| 6 | 3:05 | `python grammar.py` | The 19 productions, FIRST/FOLLOW sets, the parse table and "No conflicts: grammar is LL(1)". Point out VOID_OPEN: a separate token for void elements is what makes the grammar LL(1). |
| 7 | 3:50 | `python ll1_parser.py examples/valid.html --trace` (scroll) | Stack, lookahead and action at each step; a production expanded, a terminal matched, `Content → ε` when an end tag arrives. |
| 8 | 4:30 | `python testgen.py kinds`, then `python testgen.py generate --elements 40 -o page.html`, `python testgen.py inject page.html --kind duplicate-id -o bad.html`, `python cli.py bad.html` | The generator writes valid pages, the injector plants a known error, and the checker finds it at the reported line. |
| 9 | 5:15 | `python -m pytest -q` | 218 tests pass. |
| 10 | 5:35 | `bench/charts/1_time_vs_size.png`, `3_detection.png`, `5_errors_per_fault.png` | Linear time, within about 1.2× of html5lib; every injected error found; where html5lib differs and why (HTML5 allows omitted `</p>` and `</li>`). |
| 11 | 6:15 | — | Limitations and next steps: the end-tag cascade in the tree builder; character references are not decoded; `--fix` puts a missing end tag where the checker closed the element, which is not always where the author meant it. |
