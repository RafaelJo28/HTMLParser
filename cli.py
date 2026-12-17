"""Command-line interface for the HTML Parser and Checker."""

from __future__ import annotations

import argparse
import difflib
import os
import sys

from output import format_tree, to_json
from tree import CheckError

from ll1_parser import check as CHECK  # LL(1) parser (replaces simple_driver)
from fixer import GUESS, SAFE, fix


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Check an HTML file and print a tree or JSON."
    )
    parser.add_argument("FILE", help="HTML file to check")
    parser.add_argument(
        "--tree", action="store_true", help="print the formatted tree"
    )
    parser.add_argument(
        "--json", action="store_true", help="print the tree as JSON"
    )
    parser.add_argument(
        "--show-whitespace",
        action="store_true",
        help="show whitespace-only text nodes",
    )
    parser.add_argument(
        "--fix",
        action="store_true",
        help="print a corrected copy of the file (the file itself is never changed)",
    )
    parser.add_argument(
        "-o", "--output", metavar="OUT", help="with --fix: write the corrected copy to OUT"
    )
    parser.add_argument(
        "--diff",
        action="store_true",
        help="with --fix: print a unified diff instead of the corrected file",
    )
    return parser


def _same_file(a: str, b: str) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:  # b does not exist yet
        return os.path.abspath(a) == os.path.abspath(b)


def _fix(args, source: str, errors: list[CheckError]) -> int:
    """--fix: report the edits on stderr, write the corrected text."""
    result = fix(source)
    for f in result.fixes:
        print(
            f"{args.FILE}:{f.line}:{f.col}: fixed ({f.confidence}) {f.kind}: {f.description}",
            file=sys.stderr,
        )
    for err in result.remaining:
        print(
            f"{args.FILE}:{err.line}:{err.col}: not fixed: {err.kind}: {err.message}",
            file=sys.stderr,
        )
    if errors:
        safe = sum(f.confidence == SAFE for f in result.fixes)
        guess = sum(f.confidence == GUESS for f in result.fixes)
        print(
            f"{len(errors)} error(s) found, {len(result.fixes)} edit(s) made "
            f"({safe} safe, {guess} guess), {len(result.remaining)} error(s) left",
            file=sys.stderr,
        )

    if args.diff:
        text = "".join(
            line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
            for line in difflib.unified_diff(
                source.splitlines(keepends=True),
                result.source.splitlines(keepends=True),
                fromfile=args.FILE,
                tofile=f"{args.FILE} (fixed)",
            )
        )
    else:
        text = result.source
    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
        except OSError as exc:
            print(f"{args.output}: {exc}", file=sys.stderr)
            return 2
    else:
        sys.stdout.write(text)
    return 1 if errors else 0


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if (args.output or args.diff) and not args.fix:
        parser.error("-o and --diff need --fix")
    if args.fix and (args.tree or args.json):
        parser.error("--fix cannot be combined with --tree or --json")
    if args.output and _same_file(args.FILE, args.output):
        parser.error("-o must not be the input file; the input file is never changed")

    try:
        # newline="" keeps "\r\n" as written, so a corrected copy keeps it too
        with open(args.FILE, encoding="utf-8", newline="" if args.fix else None) as fh:
            source = fh.read()
    except OSError as exc:
        print(f"{args.FILE}: {exc}", file=sys.stderr)
        return 2

    document, errors = CHECK(source)

    # Print errors to stderr.
    for err in errors:
        print(
            f"{args.FILE}:{err.line}:{err.col}: {err.kind}: {err.message}",
            file=sys.stderr,
        )
    if errors:
        print(f"{len(errors)} error(s)", file=sys.stderr)
    else:
        print("no errors", file=sys.stderr)

    if args.fix:
        return _fix(args, source, errors)

    # Stdout carries only what was requested.
    if args.tree:
        print(format_tree(document, show_whitespace=args.show_whitespace))
    if args.json:
        print(to_json(document))

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
