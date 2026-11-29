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

This project currently uses `simple_driver.py` as a stand-in for the planned
LL(1) parser. As a result, its behavior is limited to the implemented subset
and should not be treated as full HTML5 parsing or validation.

## Project files

- `lexer.py` — DFA-based tokenizer and lexer diagnostics
- `simple_driver.py` — connects lexer tokens to the tree builder
- `tree.py` — document nodes and structural checks
- `output.py` — formatted tree and JSON serialization
- `cli.py` — command-line interface
- `test_*.py` — lexer, tree, output, and CLI tests

## Tests

Run the test suite from the project directory:

```console
python -m pytest -q
```
