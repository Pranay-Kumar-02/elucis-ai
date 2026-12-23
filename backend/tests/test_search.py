"""Global search (IMP-88, proposed): name matching with near spellings, record search on masked
text with corrected words, permissions and workspace isolation. The API tests run on the real
schema after a fake-gateway run (``test_themes.FEEDBACK``)."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import pytest
from sqlalchemy import Engine

from elucis.core.config import Settings
from elucis.modules.search.service import correct, match_text, query_words, snippet
from tests.fakes import FakeGateway
from tests.test_themes import _run, _work, analysed  # noqa: F401 - shared fixture


# ---------------------------------------------------------------- rules
def test_names_match_words_starts_and_near_spellings() -> None:
    assert match_text(["checkout"], "Checkout failures at payment") == ("exact", "name")
    assert match_text(["check"], "Checkout failures") == ("exact", "name")  # start of a word
    assert match_text(["chekout"], "Checkout failures") == ("close", "name")
    assert match_text(["checkout", "slow"], "Checkout failures", "pages are slow") == (
        "exact",
        "details",
    )
    assert match_text(["checkout", "refund"], "Checkout failures", "pages are slow") is None
    # Near spellings need 4+ letters and the same first letter.
    assert match_text(["chec"], "Checkout") == ("exact", "name")
    assert match_text(["hceckout"], "Checkout") is None


def test_filler_words_are_dropped_unless_nothing_else_is_left() -> None:
    assert query_words("What is the checkout issue?") == ["checkout", "issue"]
    assert query_words("the") == ["the"]


def test_misspelt_words_are_read_as_words_of_the_feedback() -> None:
    vocab = frozenset({"password", "checkout", "freezes", "export"})
    assert correct(["pasword", "reset"], vocab) == (["password", "reset"], True)
    assert correct(["export"], vocab) == (["export"], False)
    assert correct(["xyzzy"], vocab) == (["xyzzy"], False)  # nothing close: kept as typed
    assert correct(["exp"], vocab) == (["exp"], False)  # too short to correct


def test_snippets_centre_on_the_first_match() -> None:
    text = "word " * 40 + "the checkout froze again " + "tail " * 40
    out = snippet(text, ["checkout"])
    assert "checkout" in out and out.startswith("…") and out.endswith("…")
    assert len(out) < 220
    assert snippet("Short text", ["missing"]) == "Short text"


# ---------------------------------------------------------------- API
def _search(b: Any, ws: str, q: str) -> Any:
    return b.call("GET", f"/workspaces/{ws}/search?q={quote(q)}")


@pytest.mark.db
def test_records_are_found_before_and_after_an_analysis(
    analysed: dict[str, Any],  # noqa: F811
    worker_engine: Engine,
    api_settings: Settings,
) -> None:
    owner, ws = analysed["owner"], analysed["ws"]
    before = _search(owner, ws, "chekout")
    assert before.status_code == 200, before.text
    data = before.json()
    assert data["run_id"] is None and data["themes"] == [] and data["requests"] == []
    assert (data["corrected"], data["records_total"]) == ("checkout", 12)
    assert all("checkout" in r["snippet"].lower() for r in data["records"])

    _run(owner, ws)
    _work(worker_engine, api_settings, FakeGateway())
    themes = owner.call("GET", f"/workspaces/{ws}/themes").json()["items"]
    theme = max(themes, key=lambda t: t["record_count"])
    word = max(theme["name"].split(), key=len).strip(".,").lower()
    typo = word[0] + word[2:] if len(word) > 5 else word  # drop the second letter
    out = _search(owner, ws, typo).json()
    hit = next(h for h in out["themes"] if h["id"] == theme["id"])
    assert hit["records"] == theme["record_count"]  # the Insights figure
    assert hit["pain_point"] == theme["pain_point"]
    assert out["run_id"] is not None

    both = _search(owner, ws, "export excel").json()
    assert both["records_total"] == 12 and both["corrected"] is None
    assert all(r["theme"] is None or r["theme"]["name"] for r in both["records"])


@pytest.mark.db
def test_search_stays_in_the_workspace_and_needs_membership(
    analysed: dict[str, Any],  # noqa: F811
    browser: Any,
    worker_engine: Engine,
    api_settings: Settings,
) -> None:
    owner, ws = analysed["owner"], analysed["ws"]
    viewer, outsider = browser(), browser()
    email = viewer.sign_up()
    outsider.sign_up()
    assert owner.call("POST", f"/workspaces/{ws}/members", json={"email": email}).status_code == 201

    other = outsider.call("POST", "/workspaces", json={"name": "Elsewhere"}).json()["id"]
    file_id = outsider.call(
        "POST",
        f"/workspaces/{other}/files",
        files={
            "file": (
                "f.csv",
                b'review\n"Checkout fails on the trampoline screen, Zeppelin said"\n',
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
    assert outsider.call("POST", f"/workspaces/{other}/imports", json=body).status_code == 202
    _work(worker_engine, api_settings, FakeGateway())
    theirs = _search(outsider, other, "trampoline").json()
    assert theirs["records_total"] == 1  # it is there, for its own members
    # Search reads masked text only: a name masked at import is not findable, even there.
    assert _search(outsider, other, "zeppelin").json()["records_total"] == 0
    assert "zeppelin" not in theirs["records"][0]["snippet"].lower()

    assert _search(viewer, ws, "checkout").status_code == 200  # Viewers can search
    assert _search(outsider, ws, "checkout").status_code in (403, 404)
    mine = _search(owner, ws, "trampoline").json()
    assert mine["records_total"] == 0 and mine["records"] == []

    for bad in ("", "   ", "?!", "x" * 201):
        r = _search(owner, ws, bad)
        assert r.status_code == 422, (bad, r.text)
