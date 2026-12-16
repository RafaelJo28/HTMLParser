"""Output formatting for the HTML tree."""

from __future__ import annotations

import json
from collections import deque

from tree import Node


def to_dict(node: Node) -> dict:
    # Iterative post-order traversal (no recursion).
    # Each frame keeps the child list of its parent, so a finished node is
    # attached to its parent and not to the sibling that happens to be on
    # top of the stack.
    stack: list[list] = [[node, [], False, None]]  # [node, child_dicts, processed, parent_dicts]
    result: dict | None = None
    while stack:
        frame = stack[-1]
        cur, child_dicts, processed, parent_dicts = frame
        if not processed:
            frame[2] = True
            for child in reversed(cur.children):
                stack.append([child, [], False, child_dicts])
        else:
            stack.pop()
            if cur.kind == "document":
                d = {"type": "document", "children": child_dicts}
            elif cur.kind == "element":
                d = {
                    "type": "element",
                    "name": cur.name,
                    "attrs": {a.name: a.value for a in cur.attrs},
                    "line": cur.line,
                    "col": cur.col,
                    "children": child_dicts,
                }
            else:
                d = {
                    "type": cur.kind,
                    "value": cur.value,
                    "line": cur.line,
                    "col": cur.col,
                }
            if parent_dicts is not None:
                parent_dicts.append(d)
            else:
                result = d
    assert result is not None
    return result


def _dump_scalar(value):
    return json.dumps(value, ensure_ascii=False)


def to_json(node: Node, indent: int = 2) -> str:
    return _serialize(to_dict(node), indent)


def _serialize(root, indent):
    """Iterative JSON serializer matching json.dumps(ensure_ascii=False, indent=indent)."""
    compact = indent is None
    if compact:
        item_sep = ", "
        kv_sep = ": "
        newline = ""
        indent_str = ""
    else:
        item_sep = ","
        kv_sep = ": "
        newline = "\n"
        indent_str = " " * indent

    out = []
    # Stack frames: [kind, items, idx, level]
    # kind: 0 = dict, 1 = list
    stack = []

    def push_value(value, level):
        if isinstance(value, dict):
            items = list(value.items())
            if not items:
                out.append("{}")
                return
            stack.append([0, items, 0, level])
            out.append("{")
        elif isinstance(value, list):
            items = list(value)
            if not items:
                out.append("[]")
                return
            stack.append([1, items, 0, level])
            out.append("[")
        else:
            out.append(_dump_scalar(value))

    push_value(root, 0)

    while stack:
        kind, items, idx, level = stack[-1]
        if idx < len(items):
            stack[-1][2] = idx + 1
            if kind == 0:
                key, value = items[idx]
                if idx > 0:
                    out.append(item_sep)
                out.append(newline + indent_str * (level + 1))
                out.append(_dump_scalar(key))
                out.append(kv_sep)
                push_value(value, level + 1)
            else:
                value = items[idx]
                if idx > 0:
                    out.append(item_sep)
                out.append(newline + indent_str * (level + 1))
                push_value(value, level + 1)
        else:
            stack.pop()
            if compact:
                out.append("}" if kind == 0 else "]")
            else:
                out.append(newline + indent_str * level)
                out.append("}" if kind == 0 else "]")

    return "".join(out)


def _truncate(value: str) -> str:
    r = repr(value)
    if len(r) > 40:
        return r[:37] + "..."
    return r


def format_tree(node: Node, show_whitespace: bool = False) -> str:
    lines: list[str] = []
    # Iterative traversal with an explicit stack (no recursion).
    # Each stack entry: (node, depth, child_index)
    stack: deque[tuple[Node, int, int]] = deque()
    stack.append((node, 0, 0))

    while stack:
        cur, depth, idx = stack.pop()
        if idx == 0:
            # First visit: emit this node's line.
            indent = "  " * depth
            if cur.kind == "document":
                lines.append(f"{indent}document")
            elif cur.kind == "element":
                parts = [f"<{cur.name}"]
                if cur.attrs:
                    parts.append(" ")
                    attr_strs = []
                    for a in cur.attrs:
                        if a.value is None:
                            attr_strs.append(a.name)
                        else:
                            attr_strs.append(f'{a.name}="{a.value}"')
                    parts.append(" ".join(attr_strs))
                parts.append(f"> @{cur.line}:{cur.col}")
                lines.append(f"{indent}{''.join(parts)}")
            elif cur.kind in ("text", "rawtext", "comment", "doctype"):
                if cur.kind == "text" and not show_whitespace and cur.value.strip() == "":
                    # Skip whitespace-only text node entirely (and its children,
                    # though text nodes have none).
                    continue
                lines.append(
                    f"{indent}{cur.kind} {_truncate(cur.value)} @{cur.line}:{cur.col}"
                )
        # Push children in reverse so they are processed left-to-right.
        children = cur.children
        if idx < len(children):
            # We will come back to continue with the next child after this one.
            stack.append((cur, depth, idx + 1))
            child = children[idx]
            stack.append((child, depth + 1, 0))

    return "\n".join(lines)
