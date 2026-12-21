"""Analysis runs and the embedding step on the real schema (marker ``db``).

API-31, API-32, SVC-08 (DR-26, DR-38), D06 §10.2, AIR-22. The model is a deterministic fake
(``FakeGateway``) so these tests need no GPU; a separate live test (marker ``ollama``) uses
the real embedding model.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Callable, Iterator
from functools import partial
from typing import Any

import pytest
from sqlalchemy import Engine, text

from elucis.core.config import Settings
from elucis.modules.analysis import service
from elucis.modules.analysis.orchestrator import run_analysis
from elucis.modules.imports.pipeline import run_ingest
from elucis.workers.runtime import Worker
from tests.conftest import ApiClient
from tests.fakes import FakeGateway, fake_vector
from tests.schema_seed import bind, release_queued

pytestmark = pytest.mark.db

Browser = Callable[[], ApiClient]
FEEDBACK = (
    "review,user\n"
    "Checkout spins forever after I tap Pay,u1\n"
    "The export to Excel is slow,u2\n"
    "Please add dark mode,u3\n"
)


@pytest.fixture
def no_model_check(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "check_models", lambda _settings: None)


@pytest.fixture
def workspace(
    browser: Browser, worker_engine: Engine, api_settings: Settings
) -> Iterator[dict[str, Any]]:
    """An Owner's workspace with three imported, analysable records."""
    owner = browser()
    owner.sign_up()
    ws = owner.call("POST", "/workspaces", json={"name": "Analysis"}).json()["id"]
    file_id = owner.call(
        "POST",
        f"/workspaces/{ws}/files",
        files={"file": ("f.csv", FEEDBACK.encode(), "text/csv")},
        data={"source_type": "review"},
    ).json()["id"]
    body = {
        "source_file_id": file_id,
        "source_type": "review",
        "column_mapping": {"text": "review", "customer_id": "user"},
    }
    assert owner.call("POST", f"/workspaces/{ws}/imports", json=body).status_code == 202
    _work(worker_engine, api_settings, FakeGateway())
    yield {"ws": ws, "owner": owner}
    _work(worker_engine, api_settings, FakeGateway())  # leave no queued job behind


def _work(engine: Engine, settings: Settings, gateway: FakeGateway, wid: str = "w-an") -> None:
    worker = Worker(
        engine,
        {
            "ingest": partial(run_ingest, settings=settings),
            "analysis": partial(
                run_analysis, settings=settings, gateway_factory=lambda _s: gateway
            ),
        },
        worker_id=wid,
    )
    release_queued(engine)
    while worker.run_once():
        pass


def _start(b: ApiClient, ws: str, key: str | None = None) -> Any:
    headers = {"Idempotency-Key": key} if key else {}
    return b.call("POST", f"/workspaces/{ws}/analysis-runs", json={}, headers=headers)


def _scalar(owner_engine: Engine, ws: str, sql: str, **params: Any) -> Any:
    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(ws))
        return conn.execute(text(sql), params).scalar_one()


def test_a_run_needs_records_and_a_reachable_model(browser: Browser) -> None:
    owner = browser()
    owner.sign_up()
    ws = owner.call("POST", "/workspaces", json={"name": "Empty"}).json()["id"]
    r = _start(owner, ws)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "no_analysable_records"


def test_model_runtime_down_is_503_before_any_job(workspace: dict[str, Any]) -> None:
    r = _start(workspace["owner"], workspace["ws"])  # test settings point at a closed port
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "model_unavailable"
    runs = workspace["owner"].call("GET", f"/workspaces/{workspace['ws']}/analysis-runs").json()
    assert runs == []


@pytest.mark.usefixtures("no_model_check")
def test_run_embeds_every_analysable_record_and_becomes_current(
    workspace: dict[str, Any], worker_engine: Engine, owner_engine: Engine, api_settings: Settings
) -> None:
    owner, ws = workspace["owner"], workspace["ws"]
    key = str(uuid.uuid4())
    ref = _start(owner, ws, key)
    assert ref.status_code == 202, ref.text
    assert _start(owner, ws, key).json() == ref.json()  # Idempotency-Key repeat
    conflict = _start(owner, ws)
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "run_in_progress"

    _work(worker_engine, api_settings, FakeGateway())
    run_id = ref.json()["resource_id"]
    run = owner.call("GET", f"/workspaces/{ws}/analysis-runs/{run_id}").json()
    assert run["status"] == "succeeded"
    assert run["is_current"] is True
    assert run["report"]["eligible"] == run["report"]["embedded"] == 3
    assert run["report"]["embedding_failed"] == 0
    assert run["config"]["embedding_model"] == "qwen3-embedding:0.6b"

    norm = _scalar(
        owner_engine, ws, "SELECT max(abs(vector_norm(embedding) - 1)) FROM record_embeddings"
    )
    assert norm < 1e-5  # stored L2-normalised
    calls = _scalar(
        owner_engine, ws, "SELECT count(*) FROM llm_call_records WHERE call_id = 'EMBED'"
    )
    assert calls >= 1  # every model call is recorded (AIR-12)

    status = owner.call("GET", f"/workspaces/{ws}/analysis").json()
    assert status["analysable_records"] == 3
    assert status["current_run"]["id"] == run_id
    assert status["records_since_last_run"] == 0


@pytest.mark.usefixtures("no_model_check")
def test_a_record_that_cannot_be_embedded_is_marked_for_this_run_only(
    workspace: dict[str, Any], worker_engine: Engine, owner_engine: Engine, api_settings: Settings
) -> None:
    owner, ws = workspace["owner"], workspace["ws"]
    run_id = _start(owner, ws).json()["resource_id"]
    gateway = FakeGateway(bad=frozenset({"The export to Excel is slow"}))
    _work(worker_engine, api_settings, gateway)
    run = owner.call("GET", f"/workspaces/{ws}/analysis-runs/{run_id}").json()
    assert run["status"] == "succeeded"
    assert (run["report"]["embedded"], run["report"]["embedding_failed"]) == (2, 1)
    # First try + 2 retries, then one call per record; then one more for the request step's
    # ask ("Please add dark mode").
    assert gateway.calls == 3 + 3 + 1
    failed = _scalar(
        owner_engine,
        ws,
        "SELECT count(*) FROM record_classifications WHERE analysis_run_id = :r"
        " AND status = 'embedding_failed'",
        r=run_id,
    )
    assert failed == 1


@pytest.mark.usefixtures("no_model_check")
def test_runtime_down_leaves_the_run_for_a_retry_and_keeps_the_current_one(
    workspace: dict[str, Any], worker_engine: Engine, owner_engine: Engine, api_settings: Settings
) -> None:
    owner, ws = workspace["owner"], workspace["ws"]
    first = _start(owner, ws).json()["resource_id"]
    _work(worker_engine, api_settings, FakeGateway())
    _scalar(owner_engine, ws, "SELECT 1")
    with owner_engine.begin() as conn:  # force a re-embed for the second run
        bind(conn, uuid.UUID(ws))
        conn.execute(text("DELETE FROM record_embeddings"))
    second = _start(owner, ws).json()["resource_id"]
    _work(worker_engine, api_settings, FakeGateway(down=True))

    run = owner.call("GET", f"/workspaces/{ws}/analysis-runs/{second}").json()
    assert run["status"] == "running"  # the job waits for a retry; nothing marked failed
    status = owner.call("GET", f"/workspaces/{ws}/analysis").json()
    assert status["current_run"]["id"] == first  # previous results stay visible (AIR-22)
    failed = _scalar(
        owner_engine,
        ws,
        "SELECT count(*) FROM record_classifications WHERE analysis_run_id = :r",
        r=second,
    )
    assert failed == 0
    with owner_engine.begin() as conn:  # let the retry run now, with the model back
        bind(conn, uuid.UUID(ws))
        conn.execute(
            text(
                "UPDATE jobs SET run_after = now() - interval '1 hour' WHERE status = 'retry_wait'"
            )
        )
    _work(worker_engine, api_settings, FakeGateway())
    assert owner.call("GET", f"/workspaces/{ws}/analysis-runs/{second}").json()["status"] == (
        "succeeded"
    )


@pytest.mark.usefixtures("no_model_check")
def test_a_runtime_that_stays_down_fails_the_run_in_plain_words(
    workspace: dict[str, Any], worker_engine: Engine, owner_engine: Engine, api_settings: Settings
) -> None:
    owner, ws = workspace["owner"], workspace["ws"]
    run_id = _start(owner, ws).json()["resource_id"]
    for _ in range(3):  # every attempt the job has
        _work(worker_engine, api_settings, FakeGateway(down=True))
        with owner_engine.begin() as conn:
            bind(conn, uuid.UUID(ws))
            conn.execute(
                text(
                    "UPDATE jobs SET run_after = now() - interval '1 hour'"
                    " WHERE status = 'retry_wait'"
                )
            )
    run = owner.call("GET", f"/workspaces/{ws}/analysis-runs/{run_id}").json()
    assert run["status"] == "failed"
    assert "Start it, then run the analysis again" in run["report"]["error"]
    assert "ModelUnavailableError" not in run["report"]["error"]


def test_fake_vectors_are_not_normalised_so_the_norm_check_means_something() -> None:
    vec = fake_vector("x")
    assert abs(math.sqrt(sum(v * v for v in vec)) - 1) > 0.5


# ---------------------------------------------------------------- stage timeline (IMP-80)
STAGES = ["screen", "embed", "classify", "cluster", "stats", "name", "requests", "activate"]


def _release_retry(owner_engine: Engine, ws: str) -> None:
    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(ws))
        conn.execute(
            text(
                "UPDATE jobs SET run_after = now() - interval '1 hour' WHERE status = 'retry_wait'"
            )
        )


@pytest.mark.usefixtures("no_model_check")
def test_a_run_records_every_stage_with_times_and_stored_counts(
    workspace: dict[str, Any], worker_engine: Engine, api_settings: Settings
) -> None:
    owner, ws = workspace["owner"], workspace["ws"]
    run_id = _start(owner, ws).json()["resource_id"]
    queued = owner.call("GET", f"/workspaces/{ws}/analysis-runs/{run_id}").json()
    assert [s["name"] for s in queued["stages"]] == STAGES
    assert {s["status"] for s in queued["stages"]} == {"waiting"}

    _work(worker_engine, api_settings, FakeGateway())
    run = owner.call("GET", f"/workspaces/{ws}/analysis-runs/{run_id}").json()
    stages = {s["name"]: s for s in run["stages"]}
    assert [s["name"] for s in run["stages"]] == STAGES
    for stage in stages.values():
        assert stage["status"] == "done", stage
        assert stage["started_at"] <= stage["finished_at"]
        assert stage["attempt"] == 1 and stage["error"] is None
    assert stages["screen"]["counts"]["checked"] == 3
    assert stages["embed"]["counts"] == {"embedded": 3, "failed": 0}
    labelled = stages["classify"]["counts"]
    assert labelled["labelled"] + labelled["unlabelled"] == 3
    assert labelled["labelled"] == run["report"]["classified"]
    assert stages["requests"]["counts"]["request_groups"] == run["report"]["requests"]
    assert stages["activate"]["counts"] == {"carried_over": 0}
    assert run["retry_at"] is None and run["attempt"] == 1 and run["max_attempts"] == 3


@pytest.mark.usefixtures("no_model_check")
def test_a_run_totals_its_model_tokens_by_stage_from_the_call_records(
    workspace: dict[str, Any], worker_engine: Engine, owner_engine: Engine, api_settings: Settings
) -> None:
    """IMP-82: the run's tokens are the provider's counts on its job's call records, each
    call in exactly one stage."""
    owner, ws = workspace["owner"], workspace["ws"]
    run_id = _start(owner, ws).json()["resource_id"]
    assert owner.call("GET", f"/workspaces/{ws}/analysis-runs/{run_id}").json()["tokens"] is None
    _work(worker_engine, api_settings, FakeGateway())
    run = owner.call("GET", f"/workspaces/{ws}/analysis-runs/{run_id}").json()
    with owner_engine.begin() as conn:
        bind(conn, uuid.UUID(ws))
        calls, prompt, output = conn.execute(
            text(
                "SELECT count(*), coalesce(sum(prompt_tokens), 0), coalesce(sum(output_tokens), 0)"
                " FROM llm_call_records WHERE job_id = :job"
            ),
            {"job": run["job_id"]},
        ).one()
    used = run["tokens"]
    assert calls > 0
    assert (used["calls"], used["prompt_tokens"], used["output_tokens"]) == (calls, prompt, output)
    assert used["uncounted"] == 0
    parts = used["parts"]
    assert set(parts) <= {"embed", "classify", "name", "requests"} and "embed" in parts
    assert sum(p["calls"] for p in parts.values()) == calls
    assert sum(p["prompt_tokens"] for p in parts.values()) == prompt
    listed = owner.call("GET", f"/workspaces/{ws}/analysis-runs").json()[0]
    assert listed["tokens"] == used


@pytest.mark.usefixtures("no_model_check")
def test_a_failed_attempt_shows_the_stage_retrying_then_done_on_the_retry(
    workspace: dict[str, Any], worker_engine: Engine, owner_engine: Engine, api_settings: Settings
) -> None:
    owner, ws = workspace["owner"], workspace["ws"]
    run_id = _start(owner, ws).json()["resource_id"]
    _work(worker_engine, api_settings, FakeGateway(down=True))
    run = owner.call("GET", f"/workspaces/{ws}/analysis-runs/{run_id}").json()
    stages = {s["name"]: s for s in run["stages"]}
    assert stages["screen"]["status"] == "done"
    assert stages["embed"]["status"] == "retrying"
    assert "Ollama" in stages["embed"]["error"]
    assert "ModelUnavailableError" not in stages["embed"]["error"]
    assert stages["classify"]["status"] == "waiting"
    assert run["retry_at"] is not None and run["attempt"] == 1
    first_start = stages["embed"]["started_at"]

    _release_retry(owner_engine, ws)
    _work(worker_engine, api_settings, FakeGateway())
    run = owner.call("GET", f"/workspaces/{ws}/analysis-runs/{run_id}").json()
    stages = {s["name"]: s for s in run["stages"]}
    assert run["status"] == "succeeded" and run["retry_at"] is None
    assert stages["embed"]["status"] == "done" and stages["embed"]["error"] is None
    assert stages["embed"]["attempt"] == 2
    assert stages["embed"]["started_at"] == first_start  # the retry keeps the first start


@pytest.mark.usefixtures("no_model_check")
def test_a_run_out_of_attempts_marks_the_stage_failed_and_later_ones_waiting(
    workspace: dict[str, Any], worker_engine: Engine, owner_engine: Engine, api_settings: Settings
) -> None:
    owner, ws = workspace["owner"], workspace["ws"]
    run_id = _start(owner, ws).json()["resource_id"]
    for _ in range(3):
        _work(worker_engine, api_settings, FakeGateway(down=True))
        _release_retry(owner_engine, ws)
    run = owner.call("GET", f"/workspaces/{ws}/analysis-runs/{run_id}").json()
    stages = {s["name"]: s for s in run["stages"]}
    assert run["status"] == "failed"
    assert stages["embed"]["status"] == "failed" and stages["embed"]["attempt"] == 3
    assert all(stages[n]["status"] == "waiting" for n in STAGES[2:])


def test_an_import_reports_time_and_counts_per_stage(
    workspace: dict[str, Any], worker_engine: Engine, api_settings: Settings
) -> None:
    owner, ws = workspace["owner"], workspace["ws"]
    item = owner.call("GET", f"/workspaces/{ws}/imports").json()["items"][0]
    stages = item["report"]["stages"]
    assert set(stages["seconds"]) == {"validate", "clean", "mask", "deduplicate", "filter", "store"}
    assert all(v >= 0 for v in stages["seconds"].values())
    assert stages["masked_records"] == 0  # no personal details in this file

    file_id = owner.call(
        "POST",
        f"/workspaces/{ws}/files",
        files={
            "file": (
                "pii.csv",
                b"review\nMail me at jo@example.com about it\n  spaced    out   text here  \n",
                "text/csv",
            )
        },
        data={"source_type": "review"},
    ).json()["id"]
    body = {
        "source_file_id": file_id,
        "source_type": "review",
        "column_mapping": {"text": "review"},
    }
    ref = owner.call("POST", f"/workspaces/{ws}/imports", json=body).json()
    _work(worker_engine, api_settings, FakeGateway())
    report = owner.call("GET", f"/workspaces/{ws}/imports/{ref['resource_id']}").json()["report"]
    assert report["stages"]["masked_records"] == 1
    assert report["stages"]["cleaned"] == 1  # the extra spaces were removed
    assert report["pii_masked"].get("EMAIL", report["pii_masked"].get("email", 0)) == 1
