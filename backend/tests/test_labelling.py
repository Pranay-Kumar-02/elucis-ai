"""Labelling-sheet sampling and assignment (EXP-06): two labellers per record, equal load."""

from __future__ import annotations

from collections import Counter

import pytest

from elucis.modules.evaluation.labelling import (
    REQUEST,
    THEME,
    assignments,
    batches,
    items,
    sample,
)

IDS = [f"r{i:04d}" for i in range(1000)]


def test_sample_is_reproducible_and_seed_dependent() -> None:
    first = sample(IDS, 300)
    assert first == sample(list(reversed(IDS)), 300)
    assert len(set(first)) == 300
    assert first != sample(IDS, 300, seed="other")
    assert len(sample(IDS[:10], 300)) == 10


def test_record_in_both_samples_is_one_item_with_both_tasks() -> None:
    result = {it.record_id: it for it in items(["a", "b"], ["b", "c"])}
    assert result["a"].tasks == (THEME,)
    assert result["b"].tasks == (THEME, REQUEST)
    assert result["b"].task == "theme + request"
    assert result["c"].tasks == (REQUEST,)


def test_every_record_gets_exactly_two_labellers_with_equal_load() -> None:
    people = ["P1", "P2", "P3", "P4", "P5"]
    work = items(sample(IDS, 300), sample(IDS, 200, seed="requests"))
    split = batches(work, len(people))
    sizes = [len(b) for b in split]
    assert sum(sizes) == len(work) and max(sizes) - min(sizes) <= 1
    plan = assignments(people)
    labellers: Counter[str] = Counter()
    for first, second in plan.values():
        assert first != second
        for index in (first, second):
            labellers.update(it.record_id for it in split[index])
    assert set(labellers.values()) == {2}
    loads = [len(split[a]) + len(split[b]) for a, b in plan.values()]
    assert max(loads) - min(loads) <= 2


def test_assignments_reject_too_few_or_repeated_people() -> None:
    with pytest.raises(ValueError):
        assignments(["only"])
    with pytest.raises(ValueError):
        assignments(["same", "same"])
    with pytest.raises(ValueError):
        batches([], 1)
