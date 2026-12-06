"""Finished CP-09 statements are found while the answer JSON is still arriving (IMP-64)."""

from __future__ import annotations

import json

import pytest

from elucis.modules.assistant.stream import StatementStream

ANSWER = {
    "status": "answer",
    "statements": [
        {"text": 'Users say "checkout {freezes}" at payment [E1].', "cite": ["E1"], "quote": None},
        {"text": r"A back\slash and a ] bracket stay text.", "cite": ["E2", "E3"], "quote": "x"},
        {"text": "Nested", "cite": ["E4"], "quote": None, "extra": {"a": [1, {"b": 2}]}},
    ],
    "chart": {"kind": "counts", "items": ["T1", "T2"]},
}


@pytest.mark.parametrize("size", [1, 3, 17, 10_000])
def test_each_statement_is_handed_out_once_when_its_brace_closes(size: int) -> None:
    raw = json.dumps(ANSWER)
    stream, found, at = StatementStream(), [], []
    for i in range(0, len(raw), size):
        new = stream.feed(raw[i : i + size])
        found.extend(new)
        at.extend([i] * len(new))
    assert found == ANSWER["statements"]
    assert stream.text == raw
    if size == 1:  # the first statement is out long before the reply ends
        assert at[0] < raw.index('"chart"')


def test_a_statements_key_inside_text_or_a_nested_object_is_not_the_array() -> None:
    raw = json.dumps(
        {
            "status": "answer",
            "note": 'the "statements": [ key in a string',
            "meta": {"statements": [{"text": "not top level"}]},
            "statements": [{"text": "real", "cite": ["E1"]}],
        }
    )
    stream = StatementStream()
    assert [s for ch in raw for s in stream.feed(ch)] == [{"text": "real", "cite": ["E1"]}]


def test_an_unfinished_or_broken_statement_is_never_handed_out() -> None:
    stream = StatementStream()
    assert stream.feed('{"status": "answer", "statements": [{"text": "half') == []
    assert stream.feed('", "cite": ["E1"]') == []
    assert stream.feed("}, 7, ") == [{"text": "half", "cite": ["E1"]}]
    assert stream.feed('{"text": "x"]') == []  # malformed: never parsed
