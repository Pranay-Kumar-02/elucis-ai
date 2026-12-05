"""Train the fast classifier that labels confident records before CP-02 (SVC-09 Stage A).

A calibrated logistic regression on the record embeddings labels the records it is sure
about; every other record still goes to CP-02 (IMP-55, proposed). Training data, and never
the evaluation split:

* Zenodo 15852840 training split (``original_12756.csv``; Farah, Kabir, Ahmed, CC BY 4.0):
  label 1 -> ``bug_report``, label 0 -> ``feature_request``. Label 2 ("privacy-irrelevant")
  says nothing about our categories and is left out. These rows carry no sentiment label.
* The synthetic Brindlewick set (IMP-48): each record's theme gives its category and
  sentiment. Split by a hash of the record ID: 70% train, 15% validation, 15% test.

The confidence threshold is chosen on validation data only: the Zenodo validation split
(``val_1595.csv``) and the synthetic validation part, labelled once by CP-02 for the
comparison. Zenodo F1 scores only its privacy bug and request rows, so the rule also needs
the combined labels to agree with CP-02 alone on its other rows (``AGREEMENT_FLOOR``). The
Zenodo test split (the Evaluation workspace) is never read here.

Run from backend/; everything is written under the git-ignored ``data/fast-classifier/``,
except the artifact (``train`` step), which is a small table of numbers committed with the code::

    uv run python scripts/train_fast_classifier.py prepare  # clean, mask, embed (cached)
    uv run python scripts/train_fast_classifier.py llm      # CP-02 labels for validation
    uv run python scripts/train_fast_classifier.py train    # fit, choose the threshold

Labels from the Review page (IMP-59) are read with ``prepare --reviewed <export.jsonl>``,
which writes the ``reviewed-train``, ``reviewed-val`` and ``reviewed-test`` sets (same row
format, same hash split). ``train`` does not use them yet: how they join the training mix
and the threshold rule is decided once there are enough team labels (IMP-40).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import time
import uuid
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

from elucis.core.config import get_settings
from elucis.modules.evaluation.synthetic import THEMES
from elucis.modules.ingestion.validation import MAX_TEXT_CHARS
from elucis.modules.preprocessing import pii
from elucis.modules.preprocessing.clean import clean_text
from elucis.modules.preprocessing.noise import is_noise

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "fast-classifier"
ZENODO = ROOT / "data" / "evaluation" / "zenodo-15852840"
SYNTHETIC = ROOT / "data" / "synthetic"
ZENODO_CATEGORY = {"1": "bug_report", "0": "feature_request"}  # "2": no category label
THEME = {t.id: t for t in THEMES}
SETS = ("zenodo-val", "zenodo-train", "synthetic-train", "synthetic-val", "synthetic-test")
# The Review page's export (IMP-59), split like the synthetic set by a hash of the ID.
REVIEWED = ROOT / "data" / "review" / "reviewed-labels.jsonl"
REVIEWED_SETS = ("reviewed-train", "reviewed-val", "reviewed-test")


def synthetic_part(record_id: str) -> str:
    """70 / 15 / 15 by a hash of the ID, so the split never depends on file order."""
    bucket = int(hashlib.sha256(record_id.encode()).hexdigest(), 16) % 100
    return "train" if bucket < 70 else "val" if bucket < 85 else "test"


def _zenodo(file: str, split: str) -> list[dict[str, Any]]:
    """Rows numbered like ``prepare_zenodo.py`` (``zen-<split>-00001`` is the first row)."""
    with (ZENODO / file).open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    return [
        {
            "id": f"zen-{split}-{i:05d}",
            "raw": row["Review"],
            "category": ZENODO_CATEGORY.get(row["Label"]),
            "sentiment": None,
            "is_issue": {"1": True, "0": False}.get(row["Label"]),
            "is_request": {"0": True, "1": False}.get(row["Label"]),
        }
        for i, row in enumerate(rows, start=1)
    ]


def _synthetic(part: str) -> list[dict[str, Any]]:
    with (SYNTHETIC / "elucis-synthetic-10000-truth.csv").open(encoding="utf-8") as handle:
        truth = {row["record_id"]: row for row in csv.DictReader(handle)}
    out = []
    with (SYNTHETIC / "elucis-synthetic-10000.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            record = json.loads(line)
            if synthetic_part(record["id"]) != part:
                continue
            theme = THEME[truth[record["id"]]["theme"]]
            out.append(
                {
                    "id": record["id"],
                    "raw": record["text"],
                    "category": theme.category,
                    "sentiment": theme.sentiment,
                    "is_issue": theme.is_issue,
                    "is_request": theme.is_request,
                }
            )
    return out


def reviewed_rows(path: Path, part: str) -> list[dict[str, Any]]:
    """Labels people saved on the Review page (``GET .../review/export``), one part of them.
    The text is already masked; ``process`` leaves the placeholders as they are."""
    out = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            if synthetic_part(str(row["id"])) != part:
                continue
            fields = (row.get("category"), row.get("sentiment"), row.get("is_issue"))
            if None in fields or row.get("is_request") is None:
                continue  # a labelling-sheet label without every field (IMP-60)
            out.append(
                {
                    "id": str(row["id"]),
                    "raw": row["text"],
                    "category": row["category"],
                    "sentiment": row["sentiment"],
                    "is_issue": bool(row["is_issue"]),
                    "is_request": bool(row["is_request"]),
                }
            )
    return out


def source_rows(name: str, reviewed: Path = REVIEWED) -> list[dict[str, Any]]:
    if name in REVIEWED_SETS:
        return reviewed_rows(reviewed, name.removeprefix("reviewed-"))
    if name == "zenodo-train":
        return _zenodo("original_12756.csv", "train")
    if name == "zenodo-val":
        return _zenodo("val_1595.csv", "val")
    return _synthetic(name.removeprefix("synthetic-"))


def process(raw: str) -> tuple[str, bool]:
    """What the import does to a text (``preprocessing.prepare``): clean, noise rule, mask."""
    cleaned = clean_text(raw[:MAX_TEXT_CHARS])
    return pii.mask(cleaned).text, not is_noise(cleaned)


def embed_all(texts: list[str]) -> np.ndarray:
    from elucis.modules.analysis.config import EMBED_BATCH_SIZE  # noqa: PLC0415
    from elucis.modules.analysis.embedding import embed_with_retries  # noqa: PLC0415
    from elucis.modules.analysis.orchestrator import default_gateway  # noqa: PLC0415

    gateway = default_gateway(get_settings())
    chunks = [texts[s : s + EMBED_BATCH_SIZE] for s in range(0, len(texts), EMBED_BATCH_SIZE)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        parts = list(pool.map(lambda c: embed_with_retries(gateway, c, lambda *_: None), chunks))
    return np.array([v for part in parts for v in part], dtype=np.float32)


def load(name: str) -> tuple[list[dict[str, Any]], np.ndarray]:
    """The prepared rows (analysable ones only) and their unit-length embeddings."""
    rows = [json.loads(line) for line in (OUT / f"{name}.jsonl").open(encoding="utf-8")]
    return rows, np.load(OUT / f"{name}.npy")


def prepare(names: Iterable[str], reviewed: Path = REVIEWED) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name in names:
        # Reviewed labels grow as people review, so those sets are always rebuilt.
        if (OUT / f"{name}.npy").exists() and name not in REVIEWED_SETS:
            print(f"{name}: cached")
            continue
        start = time.perf_counter()
        rows = source_rows(name, reviewed)
        kept = []
        for row in rows:
            text, analysable = process(row.pop("raw"))
            if analysable:
                kept.append({**row, "text": text})
        vectors = embed_all([r["text"] for r in kept])
        with (OUT / f"{name}.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
            for row in kept:
                handle.write(json.dumps(row) + "\n")
        np.save(OUT / f"{name}.npy", vectors)
        print(
            f"{name}: {len(kept)} of {len(rows)} analysable, embedded in"
            f" {time.perf_counter() - start:.0f}s"
        )


def llm_labels(name: str, label: Callable[[list[str]], list[tuple[str, str] | None]]) -> None:
    """CP-02 labels for a validation set, exactly as the classify step makes them."""
    path = OUT / f"{name}.cp02.json"
    if path.exists():
        print(f"{name}: CP-02 labels cached")
        return
    from elucis.modules.analysis.classify import BATCH  # noqa: PLC0415

    rows, _ = load(name)
    texts = [r["text"] for r in rows]
    chunks = [texts[s : s + BATCH] for s in range(0, len(texts), BATCH)]
    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=4) as pool:
        parts = list(pool.map(label, chunks))
    labels = [x for part in parts for x in part]
    path.write_text(
        json.dumps({r["id"]: list(x) if x else None for r, x in zip(rows, labels, strict=True)}),
        encoding="utf-8",
    )
    print(f"{name}: {len(rows)} records labelled by CP-02 in {time.perf_counter() - start:.0f}s")


def cp02_labeller() -> Callable[[list[str]], list[tuple[str, str] | None]]:
    from elucis.modules.analysis.classify import classify_batch  # noqa: PLC0415
    from elucis.modules.analysis.orchestrator import default_gateway  # noqa: PLC0415
    from elucis.modules.analysis.tasks import TaskContext  # noqa: PLC0415

    settings = get_settings()
    gateway = default_gateway(settings)

    def label(texts: list[str]) -> list[tuple[str, str] | None]:
        tc = TaskContext(
            gateway, uuid.uuid4(), None, settings.ollama_chat_model, {"CP-02": uuid.uuid4()}
        )
        return classify_batch(tc, texts)

    return label


ISSUE = frozenset({"bug_report", "usability_issue", "performance_issue"})
C_GRID = (1.0, 10.0, 100.0)
THRESHOLDS = [round(0.5 + 0.01 * i, 2) for i in range(50)]  # 0.50 ... 0.99
F1_MARGIN = 0.01  # on validation; the owner's rule on the test split is 0.02
SENTIMENT_MARGIN = 0.02
# Zenodo F1 only scores privacy bugs and requests. Its other rows (label 2) are ordinary
# reviews of every kind, which the category model never saw labelled; on them the combined
# labels must agree with CP-02 alone on issue-or-not and request-or-not this closely.
AGREEMENT_FLOOR = 0.98
VALIDATION = ("zenodo-val", "synthetic-val")
Label = tuple[str, str] | None


def _fit(x: np.ndarray, y: list[str], c: float) -> Any:
    from sklearn.calibration import CalibratedClassifierCV  # noqa: PLC0415
    from sklearn.linear_model import LogisticRegression  # noqa: PLC0415

    model = CalibratedClassifierCV(LogisticRegression(C=c, max_iter=3000), method="sigmoid", cv=5)
    return model.fit(x, y)


def _mean(values: list[bool]) -> float | None:
    return sum(values) / len(values) if values else None


def scores(rows: list[dict[str, Any]], labels: list[Label]) -> dict[str, float | None]:
    """The measures of ``scripts/evaluate.py``; records without a label are left out."""
    from elucis.modules.analysis.requests import is_candidate  # noqa: PLC0415
    from elucis.modules.evaluation.metrics import binary_scores  # noqa: PLC0415

    pairs = [(r, x) for r, x in zip(rows, labels, strict=True) if x is not None]
    issue = binary_scores(
        [(r["is_issue"], x[0] in ISSUE) for r, x in pairs if r["is_issue"] is not None]
    )
    request = binary_scores(
        [
            (r["is_request"], is_candidate(x[0], r["text"]))
            for r, x in pairs
            if r["is_request"] is not None
        ]
    )
    return {
        "issue_f1": issue.f1,
        "request_f1": request.f1,
        "category_accuracy": _mean([r["category"] == x[0] for r, x in pairs if r["category"]]),
        "sentiment_accuracy": _mean([r["sentiment"] == x[1] for r, x in pairs if r["sentiment"]]),
    }


def agreement(
    rows: list[dict[str, Any]], combined: list[Label], llm: list[Label]
) -> dict[str, float | None]:
    """On rows without a category label: how often the combined labels give the same
    issue-or-not and request-or-not answer as CP-02 alone."""
    from elucis.modules.analysis.requests import is_candidate  # noqa: PLC0415

    pairs = [
        (r, a, b)
        for r, a, b in zip(rows, combined, llm, strict=True)
        if r["category"] is None and a is not None and b is not None
    ]
    return {
        "issue_agreement": _mean([(a[0] in ISSUE) == (b[0] in ISSUE) for _, a, b in pairs]),
        "request_agreement": _mean(
            [is_candidate(a[0], r["text"]) == is_candidate(b[0], r["text"]) for r, a, b in pairs]
        ),
    }


def _holds(s: dict[str, float | None], base: dict[str, float | None]) -> bool:
    for key, margin in (
        ("issue_f1", F1_MARGIN),
        ("request_f1", F1_MARGIN),
        ("sentiment_accuracy", SENTIMENT_MARGIN),
    ):
        if base[key] is not None and (s[key] is None or s[key] < base[key] - margin):  # type: ignore[operator]
            return False
    return all(
        s.get(key) is None or s[key] >= AGREEMENT_FLOOR  # type: ignore[operator]
        for key in ("issue_agreement", "request_agreement")
    )


def _fmt(x: float | None) -> str:
    return "-" if x is None else f"{x:.3f}"


def train() -> None:
    from elucis.db.models._common import CURRENT_EMBEDDING_MODEL  # noqa: PLC0415
    from elucis.modules.analysis.fast_classifier import (  # noqa: PLC0415
        CalibratedLinear,
        FastClassifier,
    )

    zenodo, x_zenodo = load("zenodo-train")
    synthetic, x_synthetic = load("synthetic-train")
    keep = [i for i, r in enumerate(zenodo) if r["category"]]
    x_cat = np.vstack([x_zenodo[keep], x_synthetic])
    y_cat = [zenodo[i]["category"] for i in keep] + [r["category"] for r in synthetic]
    y_sent = [r["sentiment"] for r in synthetic]
    val = {}
    for name in VALIDATION:
        rows, x = load(name)
        llm = json.loads((OUT / f"{name}.cp02.json").read_text(encoding="utf-8"))
        val[name] = (rows, x, [tuple(llm[r["id"]]) if llm[r["id"]] else None for r in rows])

    # C: the best validation accuracy, category on both sets, sentiment on the synthetic one
    best: dict[str, tuple[float, float, Any]] = {}
    for c in C_GRID:
        for kind, x_fit, y_fit in (("category", x_cat, y_cat), ("sentiment", x_synthetic, y_sent)):
            model = _fit(x_fit, y_fit, c)
            hits = [
                str(p) == r[kind]
                for rows, x, _ in val.values()
                for r, p in zip(rows, model.predict(x), strict=True)
                if r[kind]
            ]
            accuracy = sum(hits) / len(hits)
            print(f"C={c:g} {kind} validation accuracy {accuracy:.3f}")
            if kind not in best or accuracy > best[kind][1]:
                best[kind] = (c, accuracy, model)

    fast = FastClassifier(
        version="1.0.0",
        embedding_model=CURRENT_EMBEDDING_MODEL,
        threshold=0.0,
        category=CalibratedLinear.from_sklearn(best["category"][2]),
        sentiment=CalibratedLinear.from_sklearn(best["sentiment"][2]),
    )
    proposals = {name: fast.label(x) for name, (_, x, _) in val.items()}
    baseline = {name: scores(rows, llm) for name, (rows, _, llm) in val.items()}
    table, chosen = [], None
    for t in THRESHOLDS:
        row: dict[str, Any] = {"threshold": t}
        holds = True
        for name, (rows, _, llm) in val.items():
            combined: list[Label] = []
            routed = 0
            for f, x_llm in zip(proposals[name], llm, strict=True):
                if f is not None and f.confidence >= t:
                    combined.append((f.category, f.sentiment))
                else:
                    combined.append(x_llm)
                    routed += 1
            s = {**scores(rows, combined), **agreement(rows, combined, llm)}
            row[name] = {**s, "to_llm": routed / len(rows)}
            holds = holds and _holds(s, baseline[name])
        table.append(row)
        if holds and chosen is None:
            chosen = row
    if chosen is None:
        raise SystemExit("no threshold keeps validation within the margins: not adopted")

    lines = [
        "| Threshold | "
        + " | ".join(
            f"{n} to LLM | {n} issue F1 | {n} request F1 | {n} sentiment" for n in VALIDATION
        )
        + " | unlabelled zenodo-val: issue agreement | request agreement |",
        "|---" * (3 + 4 * len(VALIDATION)) + "|",
        "| CP-02 only | "
        + " | ".join(
            f"100% | {_fmt(baseline[n]['issue_f1'])} | {_fmt(baseline[n]['request_f1'])} |"
            f" {_fmt(baseline[n]['sentiment_accuracy'])}"
            for n in VALIDATION
        )
        + " | 1.000 | 1.000 |",
    ]
    for row in table:
        lines.append(
            f"| {row['threshold']:.2f} | "
            + " | ".join(
                f"{row[n]['to_llm']:.0%} | {_fmt(row[n]['issue_f1'])} | {_fmt(row[n]['request_f1'])} |"
                f" {_fmt(row[n]['sentiment_accuracy'])}"
                for n in VALIDATION
            )
            + f" | {_fmt(row['zenodo-val']['issue_agreement'])}"
            f" | {_fmt(row['zenodo-val']['request_agreement'])} |"
        )
    (OUT / "thresholds.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:3]))
    print(f"chosen threshold {chosen['threshold']}: {json.dumps(chosen)}")

    fast = FastClassifier(
        version=fast.version,
        embedding_model=fast.embedding_model,
        threshold=chosen["threshold"],
        category=fast.category,
        sentiment=fast.sentiment,
    )
    fast.save(
        trained_on={
            "zenodo_train": {
                "file": "original_12756.csv",
                "rows_used": len(keep),
                "labels": "1 -> bug_report, 0 -> feature_request; label 2 left out",
                "source": "Farah, Kabir, Ahmed, Annotated Dataset for User Review Classification "
                "in the Privacy Domain for Social Media Applications, Zenodo, "
                "doi:10.5281/zenodo.15852840, CC BY 4.0",
            },
            "synthetic_train": {
                "rows_used": len(synthetic),
                "labels": "category and sentiment of each record's theme (generated data, IMP-48)",
            },
            "never_used": "Zenodo test split (the Evaluation workspace), synthetic test part",
        },
        regularisation={"category_C": best["category"][0], "sentiment_C": best["sentiment"][0]},
        threshold_rule=f"lowest threshold keeping every validation F1 within {F1_MARGIN} and "
        f"sentiment accuracy within {SENTIMENT_MARGIN} of CP-02 alone, and, on Zenodo "
        f"validation rows without a category label, issue and request agreement with CP-02 "
        f"alone of at least {AGREEMENT_FLOOR}",
        validation={"cp02_only": baseline, "at_threshold": chosen},
    )
    print("wrote the artifact")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=["prepare", "llm", "train"])
    parser.add_argument(
        "--reviewed",
        type=Path,
        help="prepare: also clean and embed the Review page's export (reviewed-* sets)",
    )
    args = parser.parse_args()
    if args.step == "prepare":
        prepare(SETS)
        if args.reviewed:
            prepare(REVIEWED_SETS, args.reviewed)
    elif args.step == "llm":
        labeller = cp02_labeller()
        for name in VALIDATION:
            llm_labels(name, labeller)
    else:
        train()
    return 0


if __name__ == "__main__":
    sys.exit(main())
