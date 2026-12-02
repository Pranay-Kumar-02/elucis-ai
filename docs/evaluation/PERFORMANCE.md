# Performance: throughput per stage

How fast each stage of the pipeline runs on this project's reference laptop, in records per
minute, so changes for speed at scale can be measured against a fixed baseline. Accuracy is
tracked separately in [ACCURACY_REPORT.md](ACCURACY_REPORT.md); a speed change is only kept if
accuracy on the Zenodo Evaluation set holds (see the rule in the plan for 10,000 records).

## Set-up

| Item | Value |
|---|---|
| Machine | Laptop, Intel Core i7-13700HX, 14 GB RAM, NVIDIA GeForce RTX 4060 Laptop GPU (8 GB), Windows power mode "Best performance" (F-11) |
| Models | `qwen3:4b` (CP-02, CP-03, CP-04), `qwen3-embedding:0.6b` (embeddings), Ollama 0.40.4, one request at a time |
| Database | PostgreSQL 18.7 + pgvector 0.8.7 in WSL2 |
| Code | `main` at `bba1f05` (2 Dec 2026), CP-03 1.1.0 |
| Tool | `backend/scripts/measure_throughput.py` (read-only) |

## Method

- **Analysis stages** come from what every run already records: the job's start and finish,
  and `llm_call_records` (one row per model call, with its kind, job and duration). Stage
  boundaries: *embed* = job start to the last embedding call before classification; *classify*
  = to the last CP-02 call; *themes* (cluster, statistics, CP-03 naming) = to the last CP-03
  call; *requests* (CP-04 and request embeddings) = to the job's finish. Call rows are written
  when a batch commits, so each boundary is accurate to about one batch.
- **Import stages** are timed offline on the same files with the production functions:
  *read + validate* (file adapter and row validator) and *clean + mask* (cleaning, noise rule,
  Presidio masking). The masking model's one-off load (8-9 s) is not counted. The ingest job's
  own start and finish give the end-to-end import rate including database writes.
- A re-run reuses stored embeddings, so its embed stage is close to zero and is left out.
  Runs that were interrupted and resumed are excluded.

## Baseline (2 Dec 2026)

### Import

| File | Rows | Read + validate | Clean + mask | Ingest job, end to end |
|---|---|---|---|---|
| TurboTax reviews (Amazon 2023 demo) | 2,016 | 616,000 rows/min | 1,274 records/min | 1,469-1,508 rows/min |
| Zenodo test split (Evaluation) | 1,594 | 860,000 rows/min | 2,224 records/min | 2,038-2,809 rows/min |

Masking dominates import time (about 99% of the offline time); the rate depends on text
length (the TurboTax reviews are longer). Reading and validating is negligible.

### Analysis (first runs, embeddings computed)

| Workspace | Records | Embed | Classify (CP-02) | Themes | Requests (CP-04) | Total | Model time |
|---|---|---|---|---|---|---|---|
| Software reviews (demo) | 2,411 | 2,047 /min | 119 /min | 14,663 /min | 137 asks/min (275) | 23.5 min | 23.0 min |
| Evaluation (IMP-44 trial) | 1,585 | 1,243 /min | 115 /min | 10,951 /min | 136 asks/min (368) | 17.9 min | 16.9 min |
| TurboTax (IMP-44 trial) | 1,971 | 633 /min | 113 /min | 10,413 /min | 116 asks/min (186) | 22.3 min | 20.1 min |

### Analysis (re-runs, stored embeddings reused)

| Workspace | Records | Classify (CP-02) | Themes | Requests (CP-04) | Total | Model time |
|---|---|---|---|---|---|---|
| Demo: TurboTax 2014-15 | 1,971 | 112 /min | 8,520 /min | 98 asks/min (191) | 19.8 min | 19.2 min |
| Evaluation | 1,585 | 96-123 /min | 2,436-5,081 /min | 111-132 asks/min | 16.1-20.4 min | 15.3-18.3 min |

## What the baseline says

- **Classification is the bottleneck.** CP-02 runs at about 100-120 records a minute and
  takes 77-89% of each run's time. At that rate a 10,000-record analysis would spend about
  85 minutes in classification alone, plus 8-17 minutes grouping requests if 10-20% of the
  records are requests.
- **The GPU does one thing at a time.** Model time is within about 10% of wall time: calls are
  sequential and nothing else overlaps them.
- **Import is not the problem.** 10,000 rows import in about 4-8 minutes, almost all of it
  masking on the CPU.
- **Themes are cheap.** Clustering and naming take well under a minute.

Before/after numbers for the speed-at-scale changes are added below when those changes are
made.
