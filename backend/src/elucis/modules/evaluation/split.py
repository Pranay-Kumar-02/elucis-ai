"""Tuning / held-out split of labelled records (EXP-06, IMP-40).

Parameters are chosen on the tuning part only; the held-out part is looked at once, for the
chosen setting and the current one, so the reported result is not tuned to itself.

Deterministic: a record's side depends only on SHA-256(seed + record_id), so the same labels
and seed always give the same split, and adding labels later does not move existing records.
Within each labelled group the records are ordered by that hash and the first
``round(len * tuning_share)`` go to tuning, with at least one record on each side for groups
of two or more, so every group can be scored on both parts.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass

DEFAULT_SEED = "elucis-exp06-v1"
TUNING_SHARE = 0.6


@dataclass(frozen=True, slots=True)
class Split:
    tuning: frozenset[str]
    held_out: frozenset[str]


def _rank(seed: str, record_id: str) -> str:
    return hashlib.sha256(f"{seed}:{record_id}".encode()).hexdigest()


def split_records(
    groups: Mapping[str, str], *, seed: str = DEFAULT_SEED, tuning_share: float = TUNING_SHARE
) -> Split:
    """``groups``: {record_id: labelled group}."""
    by_group: dict[str, list[str]] = defaultdict(list)
    for record_id, group in groups.items():
        by_group[group].append(record_id)
    tuning: set[str] = set()
    held_out: set[str] = set()
    for members in by_group.values():
        ordered = sorted(members, key=lambda r: _rank(seed, r))
        if len(ordered) == 1:
            (tuning if _rank(seed, ordered[0]) < "8" else held_out).add(ordered[0])
            continue
        cut = min(max(round(len(ordered) * tuning_share), 1), len(ordered) - 1)
        tuning.update(ordered[:cut])
        held_out.update(ordered[cut:])
    return Split(frozenset(tuning), frozenset(held_out))
