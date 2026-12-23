"""A stored upload without one row (IMP-89): the deleted record's original text leaves the
file, and every other row stays byte for byte, so the remaining records stay traceable.

Rows are cut out of the decoded text, never re-serialised, and the result is encoded in the
file's own encoding (with its byte-order mark). A file whose encoding was only guessed (not
UTF-8, no byte-order mark) is written as UTF-8: the same text, read the same way every time,
where a shorter file could be guessed differently. The cut file is then parsed again with the
importer's own parser and must give exactly the old rows less the deleted one; anything else
raises, so a file is never replaced by one that reads differently.
"""

from __future__ import annotations

import csv
import io
import json
import re

from elucis.modules.ingestion.adapters.file_adapter import (
    _BOMS,
    EXCEL_SEP_HINT,
    LEADING_BLANK_LINES,
    PARAGRAPH_BREAK,
    SPEAKER_TURN,
    ParsedFile,
    _sniff_dialect,
    detect_encoding,
    parse_file,
)

_LINE = re.compile(r"[^\r\n]*(?:\r\n|\n|\r|$)")


class RewriteError(RuntimeError):
    """The row could not be cut out cleanly; the file is left as it was."""


def without_row(
    data: bytes, filename: str, row_number: int, segment_index: int = 0
) -> tuple[bytes, str]:
    """``data`` less data row ``row_number`` (CSV and JSON: the n-th record; JSON Lines: line n)
    or, for a transcript, less segment ``segment_index``; and the encoding it is written in."""
    bom = next((b for b, _ in _BOMS if data.startswith(b)), b"")
    enc = detect_encoding(data)
    text = enc.text
    before = parse_file(data, filename)
    if before.format == "jsonl":
        cut = _jsonl(text, row_number)
    elif before.format == "csv":
        cut = _csv(text, row_number)
    elif before.format == "json":
        cut = _json(text, row_number)
    else:
        cut = _txt(text, segment_index)
    encoding = "utf-8" if enc.converted and not bom else enc.encoding
    out = bom + _encode(cut, encoding, bom)
    _check(before, parse_file(out, filename), row_number, segment_index)
    return out, encoding


def _encode(text: str, encoding: str, bom: bytes) -> bytes:
    if bom == b"\xff\xfe":
        return text.encode("utf-16-le")
    if bom == b"\xfe\xff":
        return text.encode("utf-16-be")
    return text.encode(encoding)


def _jsonl(text: str, row_number: int) -> str:
    lines = text.split("\n")  # the importer's own split: line n is lines[n - 1]
    if not 1 <= row_number <= len(lines):
        raise RewriteError("no such line")
    del lines[row_number - 1]
    return "\n".join(lines)


def _csv(text: str, row_number: int) -> str:
    """Cut the n-th non-blank data record, quoted line breaks included."""
    stripped = LEADING_BLANK_LINES.sub("", text, count=1)
    offset = len(text) - len(stripped)
    dialect = _sniff_dialect(
        stripped, ParsedFile(format="csv", encoding="", columns=[], rows=[], row_numbers=[])
    )
    body = EXCEL_SEP_HINT.sub("", stripped, count=1)
    offset += len(stripped) - len(body)
    quote = dialect.quotechar or '"'
    start, pending, seen_header, number = 0, "", False, 0
    position = 0
    for match in _LINE.finditer(body):
        line = match.group(0)
        if not line:
            break
        if not pending:
            start = position
        pending += line
        position += len(line)
        if pending.count(quote) % 2:  # inside a quoted field: the record continues
            continue
        cells = next(csv.reader(io.StringIO(pending, newline=""), dialect), [])
        record, pending = (start, position), ""
        if not seen_header:
            seen_header = True
            continue
        if not cells or all(not c.strip() for c in cells):
            continue  # blank line: not a record
        number += 1
        if number == row_number:
            a, b = record[0] + offset, record[1] + offset
            return text[:a] + text[b:]
    raise RewriteError("no such row")


def _json(text: str, row_number: int) -> str:
    decoder = json.JSONDecoder()
    i = len(text) - len(text.lstrip())
    if text[i : i + 1] != "[":
        raise RewriteError("not an array")
    i += 1
    spans: list[tuple[int, int]] = []
    while True:
        while i < len(text) and text[i].isspace():
            i += 1
        if text[i : i + 1] == "]":
            break
        try:
            _, end = decoder.raw_decode(text, i)
        except json.JSONDecodeError as exc:
            raise RewriteError("unreadable element") from exc
        spans.append((i, end))
        i = end
        while i < len(text) and text[i].isspace():
            i += 1
        if text[i : i + 1] == ",":
            i += 1
    k = row_number - 1
    if not 0 <= k < len(spans):
        raise RewriteError("no such element")
    if k + 1 < len(spans):  # the element, its comma and the space up to the next one
        a, b = spans[k][0], spans[k + 1][0]
    elif k > 0:  # the last one: from the end of the previous element
        a, b = spans[k - 1][1], spans[k][1]
    else:
        a, b = spans[k]
    return text[:a] + text[b:]


def _txt(text: str, segment_index: int) -> str:
    """The importer reads the transcript with normalised line ends; so does this cut."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    spans: list[tuple[int, int]] = []
    turns = list(SPEAKER_TURN.finditer(text))
    if len(turns) >= 2:
        if text[: turns[0].start()].strip():
            spans.append((0, turns[0].start()))
        for i, m in enumerate(turns):
            end = turns[i + 1].start() if i + 1 < len(turns) else len(text)
            if text[m.end() : end].strip():
                # The words only: the speaker label stays (an empty turn is skipped), so the
                # transcript keeps its turns and is read the same way.
                keep_newline = end < len(text) and text[end - 1] == "\n"
                spans.append((m.end(), end - 1 if keep_newline else end))
    else:
        start = 0
        for brk in [*PARAGRAPH_BREAK.finditer(text), None]:
            end = brk.start() if brk else len(text)
            stop = brk.end() if brk else len(text)
            if text[start:end].strip():
                spans.append((start, stop))
            start = stop
    if not 0 <= segment_index < len(spans):
        raise RewriteError("no such segment")
    a, b = spans[segment_index]
    return text[:a] + text[b:]


def _row(parsed: ParsedFile, i: int) -> dict[str, str]:
    skip = {"segment_index"} if parsed.format == "txt" else set()
    return {
        c: v for c, v in zip(parsed.columns, parsed.rows[i], strict=True) if v and c not in skip
    }


def _check(before: ParsedFile, after: ParsedFile, row_number: int, segment_index: int) -> None:
    keep = [
        i
        for i, n in enumerate(before.row_numbers)
        if not (
            (before.format == "txt" and i == segment_index)
            or (before.format != "txt" and n == row_number)
        )
    ]
    if len(keep) != len(before.rows) - 1 or [_row(before, i) for i in keep] != [
        _row(after, i) for i in range(len(after.rows))
    ]:
        raise RewriteError("the cut file does not read as the old rows less one")
