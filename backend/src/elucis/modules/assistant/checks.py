"""Deterministic checks on every assistant statement before it is shown (IMP-64).

A statement passes only if:

* it cites at least one record, and every cited code is a record a tool returned in this
  answer, whose masked text was re-read from this workspace (``texts``);
* its quote, if any, and any words it puts in quotation marks, are exact substrings of the
  masked text of a cited record;
* every number in its text (quoted spans and codes removed) appears in a fact a tool
  computed (``Toolbox.numbers``). Numbers inside record text never count as facts;
* when it names exactly one theme, request group or PRD in full, its numbers are that item's
  own facts or workspace totals (``names``, ``general``): the model once gave the rank-1 item
  the record count of the rank-3 item, a real number attached to the wrong item;
* it shows no internal code (E1, T2, G3, D1) in its text; codes in brackets are removed
  before the checks (``service.tidy``), and any left inside a sentence fail;
* it does not compare in words ("more common than", "higher than"): a comparison is reasoning
  the checks cannot verify, and the model got its direction wrong on the evaluation set
  (7 records called "more common" than 11). Statements give each item's figure instead, and
  the chart compares them.

No model is involved, so the checks are fast enough to run on each statement as it streams.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Set

from elucis.modules.assistant.prompts import Cp09Statement
from elucis.modules.assistant.tools import NUMBER

CODE = re.compile(r"\b[ETGD]\d{1,3}\b")
LQ, RQ, LS, RS = chr(0x201C), chr(0x201D), chr(0x2018), chr(0x2019)  # curly quotes
# "than" outside quotes, except in "rather than" and "other than", which compare nothing.
COMPARES = re.compile(r"(?<!rather )(?<!other )\bthan\b", re.IGNORECASE)
QUOTED = re.compile(f'{LQ}[^{RQ}]*{RQ}|"[^"]*"|{LS}[^{RS}]*{RS}')


def normal_number(value: str) -> str:
    """Treat 1,201 and 1201 as the same number."""
    return value.replace(",", "")


def _named(body: str, names: Mapping[str, Set[str]]) -> str | None:
    """The one item the text names in full, or None for none or several. A name inside a
    longer named one (a theme called like part of a PRD title) counts as the longer one."""
    lowered = body.lower()
    hits = [n for n in names if n.strip() and n.lower() in lowered]
    hits = [n for n in hits if not any(n != o and n.lower() in o.lower() for o in hits)]
    return hits[0] if len(hits) == 1 else None


def problems(
    statement: Cp09Statement,
    texts: Mapping[str, str],
    numbers: Set[str],
    names: Mapping[str, Set[str]] | None = None,
    general: Set[str] = frozenset(),
) -> list[str]:
    """Why the statement fails, in words the fix call can act on; empty when it passes.

    ``names`` maps each item's name to the numbers of its own facts; ``general`` holds the
    numbers of facts that belong to no item (totals)."""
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
    body = QUOTED.sub(" ", body)
    codes = list(dict.fromkeys(CODE.findall(body)))
    if codes:  # internal codes mean nothing to the reader: citations go in cite
        reasons.append(f"it shows the codes {', '.join(codes)}; cite in cite, name items by name")
    body = CODE.sub(" ", body)
    allowed = {normal_number(n) for n in numbers}
    invented = sorted({n for n in NUMBER.findall(body) if normal_number(n) not in allowed})
    if invented:
        reasons.append(f"the numbers {', '.join(invented)} are not in the facts")
    named = _named(body, names or {})
    if named is not None:
        mine = {normal_number(n) for n in (names or {})[named] | general}
        found = {normal_number(n) for n in NUMBER.findall(body)}
        elsewhere = sorted(n for n in found if n in allowed and n not in mine)
        if elsewhere:
            reasons.append(f"the numbers {', '.join(elsewhere)} are not facts of {named}")
    if COMPARES.search(body):
        reasons.append("it compares in words; give each item's figure instead")
    return reasons
