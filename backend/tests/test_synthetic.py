"""Synthetic dataset planning and output (IMP-48): deterministic, with ground truth."""

from __future__ import annotations

import csv
import io
import json
from collections import Counter
from datetime import date

from elucis.modules.evaluation import synthetic as syn


def _themes(records: list[syn.Planned]) -> Counter[str]:
    return Counter(r.theme.id for r in records)


def test_the_plan_is_fixed_by_the_seed() -> None:
    a = syn.plan_records(500, seed=7)
    b = syn.plan_records(500, seed=7)
    c = syn.plan_records(500, seed=8)
    key = [(r.theme.id, r.source, r.created_at, r.customer_id, r.rating, r.pii) for r in a]
    assert key == [(r.theme.id, r.source, r.created_at, r.customer_id, r.rating, r.pii) for r in b]
    assert key != [(r.theme.id, r.source, r.created_at, r.customer_id, r.rating, r.pii) for r in c]


def test_themes_have_ground_truth_and_shares_sum_to_one() -> None:
    assert abs(sum(t.share for t in syn.THEMES) - 1) < 1e-9
    assert 10 <= len([t for t in syn.THEMES if t.id != "none"]) <= 15
    issues = {t.id for t in syn.THEMES if t.is_issue}
    requests = {t.id for t in syn.THEMES if t.is_request}
    assert {"calendar_sync", "attachment_crash", "slow_boards", "permissions"} <= issues
    assert requests == {"pdf_export", "dark_mode", "chat_integration"}


def test_version_follows_the_release_calendar() -> None:
    assert syn.version_on(date(2026, 3, 1)) == "4.0"
    assert syn.version_on(date(2026, 8, 9)) == "4.5"
    assert syn.version_on(date(2026, 8, 10)) == "4.6"
    assert syn.version_on(date(2026, 11, 30)) == "4.9"


def test_time_patterns_spike_fade_rise_and_start_after_a_date() -> None:
    records = syn.plan_records(6000, seed=11)

    def dates(theme: str) -> list[date]:
        return [r.created_at.date() for r in records if r.theme.id == theme]

    spike = dates("calendar_sync")
    in_window = sum(date(2026, 8, 10) <= d <= date(2026, 9, 21) for d in spike)
    assert in_window / len(spike) > 0.6  # most reports right after the 4.6 release
    fade = dates("attachment_crash")
    assert sum(d < date(2026, 6, 15) for d in fade) / len(fade) > 0.8  # fixed in 4.4
    rising = dates("pdf_export")
    early = sum(d < date(2026, 6, 1) for d in rising)
    late = sum(d >= date(2026, 9, 1) for d in rising)
    assert late > 1.5 * early
    assert all(d >= date(2026, 5, 1) for d in dates("price_increase"))
    assert all(syn.START <= r.created_at.date() <= syn.END for r in records)


def test_repeat_customers_ratings_and_fake_pii_only_where_they_belong() -> None:
    records = syn.plan_records(3000, seed=3)
    per_customer = Counter(r.customer_id for r in records)
    assert max(per_customer.values()) >= 5 and len(per_customer) < len(records)
    for r in records:
        assert (r.rating is not None) == (r.source == "review")
        if r.rating is not None and r.theme.sentiment == "negative":
            assert r.rating <= 2
        if r.pii:
            assert r.source in ("ticket", "call_note")
    assert 0.03 < sum(r.pii for r in records) / len(records) < 0.08


def test_fake_pii_is_obviously_fake() -> None:
    record = next(r for r in syn.plan_records(2000, seed=5) if r.pii)
    record.text = "The board will not load."
    text = syn.add_fake_pii(record)
    assert text.startswith("The board will not load.")
    assert "@example.com" in text or "555-01" in text
    assert any(name in text for name in syn.FAKE_NAMES)


def test_briefs_group_by_theme_source_and_rating_in_chunks() -> None:
    records = syn.plan_records(800, seed=2)
    briefs = syn.briefs(records, size=20)
    assert sorted(i for b in briefs for i in b.indices) == list(range(800))
    for b in briefs:
        assert 1 <= len(b.indices) <= 20
        assert (
            len({(records[i].theme.id, records[i].source, records[i].rating) for i in b.indices})
            == 1
        )


def test_text_filter_rejects_off_length_and_real_brands() -> None:
    ok = "The timeline takes ages to load once a board has more than a hundred tasks on it."
    assert syn.acceptable(ok, "review")
    assert not syn.acceptable("Too slow.", "ticket")
    assert not syn.acceptable(ok.replace("timeline", "Trello timeline"), "review")


def test_outputs_mark_every_record_synthetic_and_truth_matches() -> None:
    records = syn.plan_records(50, seed=9)
    for r in records:
        r.text = f"Message number {r.index} about {r.theme.label}."
    rows = [json.loads(line) for line in syn.jsonl(records).splitlines()]
    assert all(row["synthetic"] is True for row in rows)
    assert rows[0]["id"] == "syn-000001"
    truth = list(csv.DictReader(io.StringIO(syn.truth_csv(records))))
    assert [t["record_id"] for t in truth] == [row["id"] for row in rows]
    for t, r in zip(truth, records, strict=True):
        assert t["theme"] == r.theme.id
        assert t["category"] == r.theme.category
        assert t["is_issue"] == ("yes" if r.theme.is_issue else "no")
        assert t["is_feature_request"] == ("yes" if r.theme.is_request else "no")
        assert t["request_group"] == (r.theme.id if r.theme.is_request else "")


def test_the_subset_has_exactly_the_requested_size_and_keeps_theme_shares() -> None:
    records = syn.plan_records(10_000, seed=1)
    subset = syn.stratified_subset(records, 600, seed=1)
    assert len(subset) == 600
    assert [r.index for r in subset] == sorted(r.index for r in subset)
    full, part = _themes(records), _themes(subset)
    for theme, n in full.items():
        assert abs(part[theme] / 600 - n / 10_000) < 0.01
