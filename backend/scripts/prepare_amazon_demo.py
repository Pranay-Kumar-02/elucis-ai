"""Prepare the demo workspace's feedback from Amazon Reviews 2023, "Software" category.

Source: Hou, Li, He, Yan, Chen, McAuley, "Bridging Language and Items for Retrieval and
Recommendation", arXiv:2403.03952 (2024); https://amazon-reviews-2023.github.io/. The data
has no licence: the maintainers "are not in a position to assign a license" and made it
available "primarily for research purposes". The owner approved research (non-commercial)
use on 28 Nov 2026, on these conditions: the data stays local in the git-ignored ``data/``,
is never committed or redistributed, and is cited wherever it is shown. Commercial use would
need a new check.

What it does, in two streamed passes (the 0.5 GB file is never stored):

1. counts reviews per product (``parent_asin``) and month;
2. picks the product (or takes ``--asin``) and ``--months`` consecutive months whose reviews are spread most
   evenly (the most reviews when each month counts up to ``--size / --months``), so the demo
   reads like one product's feedback over time;
3. reads the file again and takes up to that many reviews per month for the product (a
   random but reproducible sample per month).

Nothing is invented or edited: the text is the review title and body as published (HTML
line breaks turned into new lines), with the reviewer ID, date and star rating. Rows are only
numbered. Customer text then goes through the normal import pipeline (PII masking applies).

Usage (from backend/)::

    uv run python scripts/prepare_amazon_demo.py
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import re
import urllib.request
from collections import Counter, defaultdict
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from elucis.core.config import REPO_ROOT

SOURCE_URL = (
    "https://mcauleylab.ucsd.edu/public_datasets/data/amazon_2023/raw/review_categories/"
    "Software.jsonl.gz"
)
OUT_DIR = REPO_ROOT / "data" / "demo"
BREAKS = re.compile(r"<br\s*/?>", re.IGNORECASE)


def lines(source: str) -> Iterator[bytes]:
    if source.startswith("https://"):
        # Only https:// reaches urlopen (checked above), never file: or custom schemes.
        request = urllib.request.Request(source, headers={"User-Agent": "dataset-prep/1.0"})  # noqa: S310
        with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
            yield from gzip.GzipFile(fileobj=response)
    else:
        with gzip.open(source, "rb") as handle:
            yield from handle


def month(ts_ms: int) -> str:
    return datetime.fromtimestamp(ts_ms / 1000, tz=UTC).strftime("%Y-%m")


def rank(key: str) -> str:
    return hashlib.sha256(f"elucis-demo:{key}".encode()).hexdigest()


def text_of(review: dict[str, Any]) -> str:
    title = (review.get("title") or "").strip()
    body = BREAKS.sub("\n", review.get("text") or "").strip()
    return f"{title}\n\n{body}" if title and body else title or body


def months_from(first: str, count: int) -> list[str]:
    year, mon = map(int, first.split("-"))
    out = []
    for _ in range(count):
        out.append(f"{year:04d}-{mon:02d}")
        year, mon = (year + 1, 1) if mon == 12 else (year, mon + 1)
    return out


def best_window(
    counts: dict[str, Counter[str]], months: int, per_month: int
) -> tuple[str, list[str], int]:
    """(product, window months, reviews it yields) with the most evenly spread reviews."""
    best: tuple[int, str, list[str]] = (0, "", [])
    for asin, by in counts.items():
        if sum(by.values()) < per_month:  # cannot fill even one month's share
            continue
        for first in sorted(by):
            window = months_from(first, months)
            score = sum(min(by.get(m, 0), per_month) for m in window)
            if score > best[0]:
                best = (score, asin, window)
    return best[1], best[2], best[0]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", default=SOURCE_URL, help="URL or local .jsonl.gz")
    parser.add_argument("--months", type=int, default=6)
    parser.add_argument("--size", type=int, default=2500)
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    parser.add_argument("--asin", help="use this product (parent_asin) instead of choosing one")
    args = parser.parse_args()
    per_month = args.size // args.months

    # Pass 1: reviews per product and month (counts only).
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    total = 0
    for raw in lines(args.source):
        total += 1
        review = json.loads(raw)
        ts = review.get("timestamp") or review.get("sort_timestamp")
        product = review.get("parent_asin") or review.get("asin")
        if ts and text_of(review) and (args.asin is None or product == args.asin):
            counts[product][month(int(ts))] += 1
        if total % 1_000_000 == 0:
            print(f"pass 1: read {total:,} reviews")
    asin, months, expected = best_window(counts, args.months, per_month)
    print(f"pass 1: {total:,} reviews; product {asin}, {months[0]} to {months[-1]}, {expected:,}")

    # Pass 2: that product's reviews in the window.
    chosen: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for raw in lines(args.source):
        review = json.loads(raw)
        if (review.get("parent_asin") or review.get("asin")) != asin:
            continue
        ts = review.get("timestamp") or review.get("sort_timestamp")
        if not ts or not text_of(review) or month(int(ts)) not in months:
            continue
        chosen[month(int(ts))].append(
            {
                "user_id": review["user_id"],
                "ts": int(ts),
                "rating": review.get("rating"),
                "text": text_of(review),
            }
        )
    sample: list[dict[str, Any]] = []
    for m in months:
        rows = sorted(chosen[m], key=lambda r: rank(f"{r['user_id']}:{r['ts']}"))
        sample.extend(rows[:per_month])
    sample.sort(key=lambda r: r["ts"])

    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"amazon-software-{asin}.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["record_id", "review", "rating", "reviewer_id", "date"])
        for n, r in enumerate(sample, start=1):
            day = datetime.fromtimestamp(r["ts"] / 1000, tz=UTC).date().isoformat()
            writer.writerow([f"amz-{n:05d}", r["text"], r["rating"], r["user_id"], day])
    by = Counter(month(r["ts"]) for r in sample)
    print(f"product {asin}: sample {len(sample):,}")
    print("per month: " + ", ".join(f"{m} {by[m]}" for m in months))
    print(f"distinct reviewers: {len({r['user_id'] for r in sample}):,}; wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
