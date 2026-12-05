"""Live progress of an analysis run (UI-05): every counted step reports done of total, and the
estimate of the time left appears only once the rate so far can be trusted."""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from typing import Any

import pytest
from pydantic import BaseModel
from sqlalchemy import Engine

from elucis.ai.ollama import CallStats
from elucis.core.config import Settings
from elucis.modules.analysis.progress import MIN_SECONDS, StepClock, remaining_seconds
from elucis.modules.analysis.tasks import run_concurrently
from tests.fakes import FakeGateway
from tests.test_themes import _run, _work, analysed  # noqa: F401 - shared fixture

T0 = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)


def _progress(done: int, total: int, base: int = 0, seconds: float = 60.0) -> dict[str, Any]:
    return {
        "step": "classify",
        "started_at": T0.isoformat(),
        "done": done,
        "total": total,
        "base": base,
        "at": (T0 + timedelta(seconds=seconds)).isoformat(),
    }


def test_the_estimate_follows_the_rate_so_far() -> None:
    # 250 of 1000 in 60 s -> 750 left at the same rate = 180 s
    at = T0 + timedelta(seconds=60)
    assert remaining_seconds(_progress(250, 1000), now=at) == 180
    # time since the last report counts as spent, and never goes below zero
    assert remaining_seconds(_progress(250, 1000), now=at + timedelta(seconds=30)) == 150
    assert remaining_seconds(_progress(250, 1000), now=at + timedelta(hours=1)) == 0


def test_a_resumed_step_does_not_count_earlier_work_as_speed() -> None:
    # 600 were done before this attempt; 100 more in 60 s -> 300 left = 180 s, not 36 s
    assert remaining_seconds(_progress(700, 1000, base=600), now=T0 + timedelta(seconds=60)) == 180


@pytest.mark.parametrize(
    "progress",
    [
        None,
        {"step": "cluster", "started_at": T0.isoformat()},  # a step without a count
        _progress(250, 1000, seconds=MIN_SECONDS - 1),  # too early
        _progress(50, 1000),  # under a tenth of the work
        _progress(0, 1000),  # nothing yet
        _progress(1000, 1000),  # finished, writing results
        _progress(0, 0),  # nothing to do
        {**_progress(250, 1000), "at": "not a time"},
    ],
)
def test_no_estimate_until_it_can_be_trusted(progress: dict[str, Any] | None) -> None:
    assert remaining_seconds(progress, now=T0 + timedelta(seconds=90)) is None


def test_the_step_clock_reports_counts_only_for_counted_steps() -> None:
    clock = StepClock("embed", total=10, base=4, started_at=T0)
    assert clock.at() | {"at": None} == {
        "step": "embed",
        "started_at": T0.isoformat(),
        "done": 4,
        "total": 10,
        "base": 4,
        "at": None,
    }
    assert clock.at(12)["done"] == 10  # never more than the total
    assert StepClock("cluster", started_at=T0).at() == {
        "step": "cluster",
        "started_at": T0.isoformat(),
    }


@pytest.mark.parametrize("concurrency", [1, 4])
def test_run_concurrently_reports_each_item_in_the_callers_thread(concurrency: int) -> None:
    caller = threading.get_ident()
    seen: list[int] = []

    def on_done(index: int) -> None:
        assert threading.get_ident() == caller
        seen.append(index)

    assert run_concurrently(lambda x: x * 2, [1, 2, 3, 4, 5], concurrency, on_done) == [
        2,
        4,
        6,
        8,
        10,
    ]
    assert sorted(seen) == [0, 1, 2, 3, 4]


# ---------------------------------------------------------------- during a run (DB)


class WatchingGateway(FakeGateway):
    """Reads the run through the API at every model call, as the dashboard's polling does."""

    def __init__(self, look: Any) -> None:
        super().__init__()
        self.look = look
        self.seen: list[tuple[str, dict[str, Any]]] = []

    def chat_json(
        self, messages: list[dict[str, str]], schema: type[BaseModel], **kwargs: Any
    ) -> tuple[BaseModel, CallStats]:
        self.seen.append((schema.__name__, self.look()))
        return super().chat_json(messages, schema, **kwargs)


@pytest.mark.db
def test_the_api_shows_each_steps_progress_while_the_run_works(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
) -> None:
    """One call at a time, so each round is one batch: the second CP-02 batch sees the first
    20 records done of 37; naming and request grouping count themes and requests."""
    owner, ws = analysed["owner"], analysed["ws"]
    run_id = _run(owner, ws)
    gateway = WatchingGateway(
        lambda: owner.call("GET", f"/workspaces/{ws}/analysis-runs/{run_id}").json()
    )
    _work(worker_engine, api_settings.model_copy(update={"analysis_concurrency": 1}), gateway)

    cp02 = [run for name, run in gateway.seen if name.startswith("Cp02Out")]
    assert [(r["step"], r["progress"]["done"], r["progress"]["total"]) for r in cp02] == [
        ("classify", 0, 37),
        ("classify", 20, 37),
    ]
    assert all(r["status"] == "running" for r in cp02)
    assert all(r["remaining_seconds"] is None for r in cp02)  # far too early to estimate

    names = [r["progress"] for name, r in gateway.seen if name == "Cp03Out"]
    assert names and [p["done"] for p in names] == list(range(len(names)))
    assert {p["total"] for p in names} == {len(names)}

    asks = [r["progress"] for name, r in gateway.seen if name == "Cp04Out"]
    assert asks and asks[0]["done"] == 0
    assert all(b["done"] > a["done"] for a, b in pairwise(asks))

    done = owner.call("GET", f"/workspaces/{ws}/analysis-runs/{run_id}").json()
    assert done["status"] == "succeeded"
    # every candidate ends up in a request group
    assert {p["total"] for p in asks} == {done["report"]["request_records"]}
    assert (done["progress"], done["remaining_seconds"]) == (None, None)
