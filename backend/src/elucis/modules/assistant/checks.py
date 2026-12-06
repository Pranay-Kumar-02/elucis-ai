"""Deterministic checks on every assistant statement before it is shown (IMP-64).

A statement passes only if:

* it cites at least one record, and every cited code is a record a tool returned in this
  answer, whose masked text was re-read from this workspace (``texts``);
* its quote, if any, and any words it puts in quotation marks, are exact substrings of the
  masked text of a cited record;
* every number in its text (quoted spans and codes removed) appears in a fact a tool
  computed (``Toolbox.numbers``). Numbers inside record text never count as facts.

No model is involved, so the checks are fast enough to run on each statement as it streams.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Set

from elucis.modules.assistant.prompts import Cp09Statement
from elucis.modules.assistant.tools import NUMBER

CODE = re.compile(r"\b[ETGD]\d{1,3}\b")
LQ, RQ, LS, RS = chr(0x201C), chr(0x201D), chr(0x2018), chr(0x2019)  # curly quotes
QUOTED = re.compile(f'{LQ}[^{RQ}]*{RQ}|"[^"]*"|{LS}[^{RS}]*{RS}')


def normal_number(value: str) -> str:
    """Treat 1,201 and 1201 as the same number."""
    return value.replace(",", "")


def problems(statement: Cp09Statement, texts: Mapping[str, str], numbers: Set[str]) -> list[str]:
    """Why the statement fails, in words the fix call can act on; empty when it passes."""
    reasons: list[str] = []
    unknown = [c for c in statement.cite if c not in texts]
    if not statement.cite:
        reasons.append("it cites no record")
    if unknown:
        reasons.append(f"it cites {', '.join(unknown)}, which no tool returned")
    known = [texts[c] for c in statement.cite if c in texts]
    if statement.quote is not None and not any(statement.quote in text for text in known):
        reasons.append("its quote is not copied exactly from a cited record")
    for span in QUOTED.findall(statement.text):  # words in quotation marks are quotes too
        inner = span[1:-1].strip()
        if inner and not any(inner in text for text in known):
            reasons.append(f"the quoted words {span} are not copied exactly from a cited record")
    body = statement.text
    if statement.quote:
        body = body.replace(statement.quote, " ")
    body = CODE.sub(" ", QUOTED.sub(" ", body))
    allowed = {normal_number(n) for n in numbers}
    invented = sorted({n for n in NUMBER.findall(body) if normal_number(n) not in allowed})
    if invented:
        reasons.append(f"the numbers {', '.join(invented)} are not in the facts")
    return reasons
