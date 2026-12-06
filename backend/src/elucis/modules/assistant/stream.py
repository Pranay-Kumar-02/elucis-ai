"""Pull finished statements out of a CP-09 answer while its JSON is still arriving.

The answer turn streams a JSON object such as
``{"status": "answer", "statements": [{...}, {...}], "chart": null}``. Each element of
``statements`` is handed out as soon as its closing brace arrives, so the server can check
it and show it at once (IMP-64). Nothing here trusts the content: callers validate every
statement before it is shown.
"""

from __future__ import annotations

import json
from typing import Any

KEY = '"statements"'


class StatementStream:
    """Feed text pieces; get back each completed object in the ``statements`` array."""

    def __init__(self) -> None:
        self.text = ""
        self._pos = 0  # next character to scan
        self._depth = 0  # brace and bracket depth
        self._in_string = False
        self._escaped = False
        self._array_depth: int | None = None  # depth just inside the statements array
        self._start: int | None = None  # where the current statement object starts

    def feed(self, piece: str) -> list[dict[str, Any]]:
        self.text += piece
        found: list[dict[str, Any]] = []
        while self._pos < len(self.text):
            char = self.text[self._pos]
            if self._in_string:
                if self._escaped:
                    self._escaped = False
                elif char == "\\":
                    self._escaped = True
                elif char == '"':
                    self._in_string = False
            elif char == '"':
                self._in_string = True
            elif char in "{[":
                if char == "[" and self._array_depth is None and self._after_key():
                    self._array_depth = self._depth + 1
                elif char == "{" and self._depth == self._array_depth:
                    self._start = self._pos
                self._depth += 1
            elif char in "}]":
                self._depth -= 1
                if char == "}" and self._start is not None and self._depth == self._array_depth:
                    found.extend(self._parse(self.text[self._start : self._pos + 1]))
                    self._start = None
                elif (
                    char == "]"
                    and self._array_depth is not None
                    and (self._depth == self._array_depth - 1)
                ):
                    self._array_depth = -1  # the array is closed; never reopen it
            self._pos += 1
        return found

    def _after_key(self) -> bool:
        """Whether the ``[`` just reached opens the top-level ``statements`` value."""
        if self._depth != 1:
            return False
        before = self.text[: self._pos].rstrip()
        return before.endswith(":") and before[:-1].rstrip().endswith(KEY)

    @staticmethod
    def _parse(raw: str) -> list[dict[str, Any]]:
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            return []
        return [value] if isinstance(value, dict) else []
