"""A stored upload less one row (IMP-89): the deleted row's text leaves the file, and the rest
of the file stays exactly as it was, so every other record still points at its own row."""

from __future__ import annotations

import pytest

from elucis.modules.deletion.rewrite import RewriteError, without_row
from elucis.modules.ingestion.adapters.file_adapter import parse_file

FILES = {
    "a.csv": 'id,text\n1,"first, with comma"\n\n2,"multi\nline ""quoted"""\r\n3,third row\n',
    "b.csv": "\n\nsep=;\nid;text\n1;one here\n2;two here\n3;three here",
    "c.jsonl": '{"text":"one here"}\n\n{"text":"two here"}\n{"text":"three here","x":1}\n',
    "d.json": '[\n  {"text": "one here"},\n  {"text": "two here"},\n  {"text": "three here"}\n]\n',
    "e.txt": "Agent: hello there\nCustomer: my app crashes\nAgent: sorry to hear\n",
    "f.txt": "First paragraph.\n\nSecond paragraph here.\n\nThird one.",
}


def _cuts(data: bytes, name: str) -> list[tuple[int, int, str]]:
    parsed = parse_file(data, name)
    col = parsed.columns.index("text")
    return [
        (n, i if parsed.format == "txt" else 0, parsed.rows[i][col])
        for i, n in enumerate(parsed.row_numbers)
    ]


def _one_slice_removed(before: bytes, after: bytes) -> bool:
    """``after`` is ``before`` with one contiguous run of bytes taken out, nothing else."""
    head = next((i for i, (a, b) in enumerate(zip(before, after, strict=False)) if a != b), None)
    head = len(after) if head is None else head
    return before[:head] == after[:head] and before.endswith(after[head:])


@pytest.mark.parametrize("name", sorted(FILES))
def test_each_row_leaves_its_file_and_the_rest_stays_byte_for_byte(name: str) -> None:
    data = FILES[name].encode("utf-8")
    before = parse_file(data, name)
    for row_number, segment, removed in _cuts(data, name):
        out, encoding = without_row(data, name, row_number, segment)
        assert encoding == "utf-8"
        assert removed.encode() not in out, (name, removed)
        assert _one_slice_removed(data, out), (name, removed)
        after = parse_file(out, name)
        kept = [r for i, r in enumerate(before.rows) if r[before.columns.index("text")] != removed]
        assert [r[after.columns.index("text")] for r in after.rows] == [
            r[before.columns.index("text")] for r in kept
        ]


def test_a_transcript_keeps_the_turn_without_its_words() -> None:
    data = FILES["e.txt"].encode()
    out, _ = without_row(data, "e.txt", 1, 1)
    assert b"my app crashes" not in out and b"Customer:" in out
    after = parse_file(out, "e.txt")
    col = after.columns.index("text")
    assert [r[col] for r in after.rows] == ["hello there", "sorry to hear"]


def test_the_file_keeps_its_encoding_and_byte_order_mark() -> None:
    data = "id,text\n1,café au lait\n2,naïve question\n".encode("utf-8-sig")
    out, encoding = without_row(data, "g.csv", 1)
    assert out.startswith(b"\xef\xbb\xbf") and "café".encode() not in out
    assert out.decode("utf-8-sig") == "id,text\n2,naïve question\n"
    assert encoding == "utf-8"

    data = "id,text\n1,hello there\n2,world here\n".encode("utf-16")
    out, encoding = without_row(data, "h.csv", 2)
    assert out[:2] == data[:2] and out.decode("utf-16") == "id,text\n1,hello there\n"
    assert encoding.startswith("utf-16")


def test_a_guessed_encoding_is_written_back_as_utf_8() -> None:
    data = "id;text\n1;caf\xe9 noir\n2;na\xefve ask\n".encode("cp1252")
    out, encoding = without_row(data, "i.csv", 2)
    assert encoding == "utf-8" and out.decode("utf-8") == "id;text\n1;caf\xe9 noir\n"


@pytest.mark.parametrize(("name", "row"), [("a.csv", 9), ("c.jsonl", 2), ("d.json", 0)])
def test_a_row_that_is_not_in_the_file_changes_nothing(name: str, row: int) -> None:
    with pytest.raises(RewriteError):
        without_row(FILES[name].encode(), name, row)
