"""Command-line interface for the HTML Parser and Checker."""

from __future__ import annotations

import argparse
import sys

from output import format_tree, to_json
from tree import CheckError

# Stand-in for the LL(1) parser; to be swapped for the real parser later.
CHECK = None  # type: ignore[assignment]

from simple_driver import check  # noqa: E402

CHECK = check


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
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        with open(args.FILE, encoding="utf-8") as fh:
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

    # Stdout carries only what was requested.
    if args.tree:
        print(format_tree(document, show_whitespace=args.show_whitespace))
    if args.json:
        print(to_json(document))

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
