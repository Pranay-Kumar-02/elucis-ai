"""Concurrent model calls (IMP-49): results in input order; one at a time by default."""

from __future__ import annotations

import threading
import time

import pytest

from elucis.modules.analysis.tasks import run_concurrently


def test_one_at_a_time_by_default_and_results_keep_input_order() -> None:
    active, peak = 0, 0
    lock = threading.Lock()

    def call(x: int) -> int:
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.01)
        with lock:
            active -= 1
        return x * x

    assert run_concurrently(call, [3, 1, 2], 1) == [9, 1, 4]
    assert peak == 1
    assert run_concurrently(call, list(range(8)), 4) == [x * x for x in range(8)]
    assert peak == 4  # four calls were in flight at once


def test_an_error_in_any_call_reaches_the_caller() -> None:
    def call(x: int) -> int:
        if x == 2:
            raise RuntimeError("model down")
        return x

    with pytest.raises(RuntimeError, match="model down"):
        run_concurrently(call, [1, 2, 3], 3)
