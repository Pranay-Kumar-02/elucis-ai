"""Labelling sheets for EXP-06 (docs/evaluation/LABELLING_GUIDE.md): sample, batch, assign.

Every record is labelled by exactly two people, so agreement can be measured. Records are
split into as many batches as there are labellers, and labeller *i* gets batches *i* and
*i + 1* (a ring), so each batch has two labellers and each person the same load.

Deterministic: a record's place depends only on SHA-256(seed + record_id), so rerunning with
the same inputs gives the same sheets.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

DEFAULT_SEED = "exp-06-labelling"
THEME, REQUEST = "theme", "request"
SHEET_COLUMNS = (
    "batch",
    "record_id",
    "task",
    "text",
    "theme_group",
    "request_group",
    "labeller",
    "notes",
)


def _rank(seed: str, record_id: str) -> str:
    return hashlib.sha256(f"{seed}:{record_id}".encode()).hexdigest()


def sample(ids: Iterable[str], n: int, seed: str = DEFAULT_SEED) -> list[str]:
    """``n`` record IDs chosen at random but reproducibly (all of them if fewer)."""
    return sorted(set(ids), key=lambda rid: _rank(seed, rid))[:n]


@dataclass(frozen=True, slots=True)
class Item:
    record_id: str
    tasks: tuple[str, ...]  # THEME and/or REQUEST

    @property
    def task(self) -> str:
        return " + ".join(self.tasks)


def items(theme_ids: Iterable[str], request_ids: Iterable[str]) -> list[Item]:
    """One item per record; a record in both samples is labelled for both in one pass."""
    themes, requests = set(theme_ids), set(request_ids)
    return [
        Item(rid, tuple(t for t, chosen in ((THEME, themes), (REQUEST, requests)) if rid in chosen))
        for rid in sorted(themes | requests)
    ]


def batches(all_items: Sequence[Item], count: int, seed: str = DEFAULT_SEED) -> list[list[Item]]:
    """``count`` batches of near-equal size, each mixing theme and request work."""
    if count < 2:
        raise ValueError("two labellers per record need at least two batches")
    ordered = sorted(all_items, key=lambda it: _rank(seed + ":batch", it.record_id))
    return [ordered[i::count] for i in range(count)]


def assignments(people: Sequence[str]) -> dict[str, tuple[int, int]]:
    """{person: (batch index, batch index)}: a ring, so every batch gets two people."""
    if len(people) < 2 or len(set(people)) != len(people):
        raise ValueError("need at least two distinct labellers")
    n = len(people)
    return {person: (i, (i + 1) % n) for i, person in enumerate(people)}


def batch_name(index: int) -> str:
    return chr(ord("A") + index)
