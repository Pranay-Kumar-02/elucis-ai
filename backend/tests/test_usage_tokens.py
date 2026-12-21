"""Token totals (IMP-82): attribution of calls to stages and parts, without a database."""

from __future__ import annotations

import uuid

from elucis.modules.usage.tokens import for_answer, run_stage

JOB = uuid.uuid4()


def test_embeddings_after_the_first_other_call_belong_to_the_requests_step() -> None:
    rows = [
        (1, JOB, "EMBED", 100, None),
        (2, JOB, "EMBED", 120, None),
        (3, JOB, "CP-02", 500, 40),
        (4, JOB, "CP-03", 300, 20),
        (5, JOB, "CP-04", 200, 30),
        (6, JOB, "EMBED", 50, None),
    ]
    assert [stage for stage, _p, _o in run_stage(rows)] == [
        "embed",
        "embed",
        "classify",
        "name",
        "requests",
        "requests",
    ]


def test_calls_without_counts_are_counted_apart_and_left_out_of_the_totals() -> None:
    used = for_answer(
        [
            {"call_id": "CP-09/plan", "prompt_tokens": 400, "output_tokens": 30},
            {"call_id": "EMBED", "prompt_tokens": 12, "output_tokens": None},
            {"call_id": "CP-09/answer", "prompt_tokens": None, "output_tokens": None},
        ]
    )
    assert used is not None
    assert (used.calls, used.prompt_tokens, used.output_tokens, used.uncounted) == (3, 412, 30, 1)
    assert used.parts["CP-09/answer"].uncounted == 1
    assert for_answer([]) is None
