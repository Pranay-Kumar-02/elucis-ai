"""JSON Lines input (.jsonl / .ndjson, IMP-47): one JSON object per line, read like JSON."""

from __future__ import annotations

import json

import pytest

from elucis.core.errors import ValidationFailedError
from elucis.modules.ingestion.adapters.base import (
    MAX_RECORDS_PER_IMPORT,
    ColumnMapping,
    RowDefect,
)
from elucis.modules.ingestion.adapters.file_adapter import FileAdapter, parse_file


def _lines(*objects: object) -> bytes:
    return ("\n".join(json.dumps(o) for o in objects) + "\n").encode()


def test_each_line_is_one_record_with_the_union_of_columns() -> None:
    data = _lines({"text": "Export fails", "rating": 2}, {"text": "Love it", "user": "u-1"})
    parsed = parse_file(data, "feedback.jsonl")
    assert parsed.format == "jsonl"
    assert parsed.columns == ["text", "rating", "user"]
    assert parsed.rows == [["Export fails", "2", ""], ["Love it", "", "u-1"]]
    assert parsed.row_numbers == [1, 2]
    assert parsed.defects == {}


def test_ndjson_extension_is_the_same_format() -> None:
    assert parse_file(_lines({"text": "a"}), "export.NDJSON").format == "jsonl"


def test_a_malformed_line_becomes_a_row_defect_and_the_rest_still_reads() -> None:
    data = b'{"text": "first"}\n{"text": "broken\n{"text": "third"}\n'
    adapter = FileAdapter(data, "f.jsonl", ColumnMapping(text="text"))
    assert adapter.parsed.row_numbers == [1, 2, 3]
    assert adapter.parsed.rows[0] == ["first"] and adapter.parsed.rows[2] == ["third"]
    defect = adapter.parsed.defects[2]
    assert defect.code == "invalid_json_line"
    assert defect.message.startswith("Line 2 is not valid JSON")
    [(batch, _)] = list(adapter.fetch())
    assert [i.text for i in batch] == ["first", "", "third"]
    assert batch[1].defect == defect  # validation rejects just this row (DR-36)
    assert any("1 line(s) are not valid JSON" in w for w in adapter.parsed.warnings)


def test_a_line_that_is_not_an_object_is_rejected_with_its_line_number() -> None:
    parsed = parse_file(b'{"text": "ok"}\n[1, 2]\n"just text"\n', "f.jsonl")
    assert parsed.defects == {
        2: RowDefect("not_an_object", "Line 2 is not a JSON object."),
        3: RowDefect("not_an_object", "Line 3 is not a JSON object."),
    }


def test_blank_lines_are_skipped_and_row_numbers_are_file_lines() -> None:
    data = b'\n{"text": "a"}\n\n   \r\n{"text": "b"}\r\n\n'
    parsed = parse_file(data, "f.jsonl")
    assert parsed.rows == [["a"], ["b"]]
    assert parsed.row_numbers == [2, 5]  # a row error names the line in the file
    assert parsed.record_count == 2


def test_nested_objects_are_flattened_exactly_like_json() -> None:
    record = {"text": "t", "author": {"id": "a-1", "plan": {"tier": {"name": "pro"}}}, "tags": [1]}
    as_jsonl = parse_file(_lines(record), "f.jsonl")
    as_json = parse_file(json.dumps([record]).encode(), "f.json")
    assert as_jsonl.columns == as_json.columns
    assert as_jsonl.rows == as_json.rows


def test_utf8_bom_is_removed() -> None:
    parsed = parse_file(b"\xef\xbb\xbf" + _lines({"text": "café"}), "f.jsonl")
    assert parsed.columns == ["text"]
    assert parsed.rows == [["café"]]


@pytest.mark.parametrize("data", [b"", b"\n\n  \n"])
def test_an_empty_file_is_refused(data: bytes) -> None:
    with pytest.raises(ValidationFailedError, match="empty"):
        parse_file(data, "f.jsonl")


def test_the_record_limit_applies() -> None:
    data = b"\n".join(b'{"text": "r"}' for _ in range(MAX_RECORDS_PER_IMPORT + 1))
    parsed = parse_file(data, "big.jsonl")
    assert parsed.exceeds_record_limit
    assert any("at most 20,000" in w for w in parsed.warnings)
