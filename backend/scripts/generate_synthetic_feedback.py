"""Generate synthetic customer feedback for the fictional product Brindlewick (IMP-48).

The plan (theme, source, date, version, customer, rating, fake personal data) is fixed by the
seed (``elucis.modules.evaluation.synthetic``); the local model writes the text from one
brief per group of records, through the same Ollama client the product uses (JSON schema
output, thinking off). Calls run concurrently; results are applied in brief order, so the
output does not depend on which call finishes first. Exact duplicates, off-length messages
and messages naming a real brand are dropped and refilled in further rounds.

Outputs (in ``data/synthetic/``, git-ignored; every record has ``"synthetic": true``)::

    elucis-synthetic-<N>.jsonl            all records
    elucis-synthetic-<N>-truth.csv        ground truth in the labelling-sheet format + theme
    parts/elucis-synthetic-<N>-<source>.jsonl   one file per source, for import
    (the same three for the --subset size, a stratified sample of the full set)

Usage (from backend/)::

    uv run python scripts/generate_synthetic_feedback.py --n 10000 --subset 600
"""

from __future__ import annotations

import argparse
import math
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pydantic import BaseModel, Field

from elucis.ai.ollama import InvalidModelOutputError, OllamaClient
from elucis.core.config import REPO_ROOT, get_settings
from elucis.core.errors import ModelUnavailableError
from elucis.modules.evaluation import synthetic as syn


class Messages(BaseModel):
    messages: list[str] = Field(min_length=1, max_length=40)


def _call(client: OllamaClient, model: str, prompt: str, seed: int) -> list[str]:
    try:
        out, _ = client.chat_json(
            [{"role": "system", "content": syn.SYSTEM_PROMPT}, {"role": "user", "content": prompt}],
            Messages,
            model=model,
            temperature=0.9,
            seed=seed,
            num_predict=3000,
        )
    except (InvalidModelOutputError, ModelUnavailableError):
        return []  # refilled in the next round
    return [m.strip() for m in out.messages]


def generate(records: list[syn.Planned], args: argparse.Namespace) -> None:
    client = OllamaClient(get_settings(), timeout_s=600)
    seen: set[str] = set()
    pending = syn.briefs(records, args.batch)
    started = time.monotonic()
    for round_no in range(args.max_rounds):
        if not pending:
            break
        jobs = []
        for b_no, brief in enumerate(pending):
            # Ask for a few extra so filtering rarely leaves gaps.
            count = len(brief.indices) + math.ceil(len(brief.indices) * 0.2)
            seed = args.seed * 1000 + round_no * 100_000 + b_no
            jobs.append((syn.prompt_for(brief, records, count), seed))
        with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            replies = list(pool.map(lambda j: _call(client, args.model, *j), jobs))
        short: list[syn.Brief] = []
        for brief, reply in zip(pending, replies, strict=True):  # brief order: deterministic
            source = records[brief.indices[0]].source
            usable = iter(
                t for t in reply if syn.acceptable(t, source) and syn.normalise(t) not in seen
            )
            missing: list[int] = []
            for index in brief.indices:
                text = next(usable, None)
                if text is None:
                    missing.append(index)
                    continue
                seen.add(syn.normalise(text))
                records[index].text = text
            if missing:
                short.append(syn.Brief(brief.key, tuple(missing)))
        done = sum(1 for r in records if r.text)
        print(
            f"round {round_no + 1}: {len(pending)} calls, {done:,}/{len(records):,} written, "
            f"{time.monotonic() - started:,.0f} s",
            flush=True,
        )
        pending = short
    client.close()


def write(records: list[syn.Planned], out: Path, size: int) -> None:
    (out / "parts").mkdir(parents=True, exist_ok=True)
    stem = f"elucis-synthetic-{size}"
    (out / f"{stem}.jsonl").write_text(syn.jsonl(records), encoding="utf-8", newline="\n")
    (out / f"{stem}-truth.csv").write_text(syn.truth_csv(records), encoding="utf-8", newline="")
    for source in syn.SOURCES:
        part = [r for r in records if r.source == source]
        (out / "parts" / f"{stem}-{source}.jsonl").write_text(
            syn.jsonl(part), encoding="utf-8", newline="\n"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--n", type=int, default=10_000)
    parser.add_argument("--subset", type=int, default=600)
    parser.add_argument("--seed", type=int, default=20261202)
    parser.add_argument("--batch", type=int, default=20, help="messages per model call")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--max-rounds", type=int, default=6)
    parser.add_argument("--model", default=get_settings().ollama_chat_model)
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "data" / "synthetic")
    args = parser.parse_args()

    records = syn.plan_records(args.n, args.seed)
    generate(records, args)
    written = [r for r in records if r.text]
    for r in written:
        if r.pii:
            r.text = syn.add_fake_pii(r)
    write(written, args.out, args.n)
    subset = syn.stratified_subset(written, args.subset, args.seed)
    write(subset, args.out, args.subset)
    s = syn.summarise(written)
    print(
        f"wrote {s.total:,} records ({len(records) - s.total:,} without text after "
        f"{args.max_rounds} rounds), {s.customers:,} customers, {s.with_pii:,} with fake PII; "
        f"subset {len(subset):,} -> {args.out}"
    )
    print("by source:", dict(s.by_source))
    print("by theme:", dict(s.by_theme))


if __name__ == "__main__":
    main()
