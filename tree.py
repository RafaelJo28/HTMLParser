"""HTML tree builder for the HTML Parser and Checker project."""

from __future__ import annotations

from dataclasses import dataclass, field

from lexer import VOID_ELEMENTS


@dataclass
class CheckError:
    line: int
    col: int
    kind: str
    message: str
    # Extra position for the fixer; not part of equality or repr.
    #   unclosed-element: where the element was closed for the author
    #                     (the outer end tag, or end of file)
    #   stray-end-tag:    the innermost element open at that point, if any
    related: tuple[int, int] | None = field(default=None, compare=False, repr=False)

    def __str__(self) -> str:
        return f"{self.line}:{self.col}: [{self.kind}] {self.message}"


@dataclass
class Attr:
    name: str
    value: str | None
    line: int
    col: int


@dataclass
class Node:
    kind: str
    name: str = ""
    value: str = ""
    attrs: list[Attr] = field(default_factory=list)
    children: list["Node"] = field(default_factory=list)
    line: int = 0
    col: int = 0


class TreeBuilder:
    def __init__(self) -> None:
        self.document = Node(kind="document")
        self.stack: list[Node] = []
        self.errors: list[CheckError] = []
        self.ids: dict[str, tuple[int, int]] = {}
        self._name_counts: dict[str, int] = {}

    def _parent(self) -> Node:
        return self.stack[-1] if self.stack else self.document

    def _top_pos(self) -> tuple[int, int] | None:
        return (self.stack[-1].line, self.stack[-1].col) if self.stack else None

    def on_doctype(self, value: str, line: int, col: int) -> None:
        self._parent().children.append(
            Node(kind="doctype", value=value, line=line, col=col)
        )

    def on_open(
        self, name: str, attrs: list[Attr], line: int, col: int, leaf: bool = False
    ) -> Node:
        # 1. Create the element Node and attach it.
        node = Node(kind="element", name=name, attrs=list(attrs), line=line, col=col)
        self._parent().children.append(node)

        # 2. Duplicate attributes.
        seen: set[str] = set()
        kept: list[Attr] = []
        for attr in attrs:
            if attr.name in seen:
                self.errors.append(
                    CheckError(
                        attr.line,
                        attr.col,
                        "duplicate-attribute",
                        f'duplicate attribute "{attr.name}" on <{name}>; '
                        f"the first value is kept",
                    )
                )
                continue
            seen.add(attr.name)
            kept.append(attr)
        node.attrs = kept

        # 3. Duplicate ids.
        for attr in kept:
            if attr.name == "id" and attr.value:
                if attr.value in self.ids:
                    first_line, first_col = self.ids[attr.value]
                    self.errors.append(
                        CheckError(
                            attr.line,
                            attr.col,
                            "duplicate-id",
                            f'id "{attr.value}" was first used at '
                            f"{first_line}:{first_col}",
                        )
                    )
                else:
                    self.ids[attr.value] = (attr.line, attr.col)

        # 4. Push unless leaf.
        if not leaf:
            self.stack.append(node)
            self._name_counts[name] = self._name_counts.get(name, 0) + 1
        return node

    def on_end(self, name: str, line: int, col: int) -> int:
        # a. Void end tag.
        if name in VOID_ELEMENTS:
            self.errors.append(
                CheckError(
                    line,
                    col,
                    "void-end-tag",
                    f"</{name}> closes a void element; void elements never take "
                    f"an end tag",
                )
            )
            return 0

        # b. Top of stack matches.
        if self.stack and self.stack[-1].name == name:
            self.stack.pop()
            self._name_counts[name] = self._name_counts.get(name, 0) - 1
            if self._name_counts[name] <= 0:
                del self._name_counts[name]
            return 1

        # c. Name occurs deeper in the stack.
        if self._name_counts.get(name, 0) == 0:
            # d. Stray end tag.
            self.errors.append(
                CheckError(
                    line,
                    col,
                    "stray-end-tag",
                    f"</{name}> has no matching start tag",
                    related=self._top_pos(),
                )
            )
            return 0

        match_index = -1
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i].name == name:
                match_index = i
                break
        if match_index != -1:
            # Elements above the match are unclosed; the match itself is closed.
            for element in self.stack[match_index + 1:]:
                self.errors.append(
                    CheckError(
                        element.line,
                        element.col,
                        "unclosed-element",
                        f"<{element.name}> opened here is never closed "
                        f"(implicitly closed by </{name}> at {line}:{col})",
                        related=(line, col),
                    )
                )
            count = len(self.stack) - match_index
            popped = self.stack[match_index:]
            del self.stack[match_index:]
            for element in popped:
                self._name_counts[element.name] = self._name_counts.get(element.name, 0) - 1
                if self._name_counts[element.name] <= 0:
                    del self._name_counts[element.name]
            return count

        # d. Stray end tag.
        self.errors.append(
            CheckError(
                line,
                col,
                "stray-end-tag",
                f"</{name}> has no matching start tag",
                related=self._top_pos(),
            )
        )
        return 0

    def on_text(self, value: str, line: int, col: int) -> None:
        self._parent().children.append(
            Node(kind="text", value=value, line=line, col=col)
        )

    def on_rawtext(self, value: str, line: int, col: int) -> None:
        self._parent().children.append(
            Node(kind="rawtext", value=value, line=line, col=col)
        )

    def on_comment(self, value: str, line: int, col: int) -> None:
        self._parent().children.append(
            Node(kind="comment", value=value, line=line, col=col)
        )

    def finish(self, line: int, col: int) -> tuple[Node, list[CheckError]]:
        # Unclosed elements, innermost first.
        for element in reversed(self.stack):
            self.errors.append(
                CheckError(
                    element.line,
                    element.col,
                    "unclosed-element",
                    f"<{element.name}> opened here is never closed before end of file",
                    related=(line, col),
                )
            )
        for element in self.stack:
            self._name_counts[element.name] = self._name_counts.get(element.name, 0) - 1
            if self._name_counts[element.name] <= 0:
                del self._name_counts[element.name]
        self.stack.clear()
        self.errors.sort(key=lambda e: (e.line, e.col))
        return self.document, self.errors
