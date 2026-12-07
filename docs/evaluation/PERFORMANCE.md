# Performance: throughput per stage

How fast each stage of the pipeline runs on this project's reference laptop, in records per
minute, so changes for speed at scale can be measured against a fixed baseline. Accuracy is
tracked separately in [ACCURACY_REPORT.md](ACCURACY_REPORT.md); a speed change is only kept if
accuracy on the Zenodo Evaluation set holds (no F1 drops by more than 0.02).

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

## Speed at scale: before and after (4 Dec 2026)

One change made the difference: **concurrent model calls** (IMP-49). The worker sends 4 calls
at once (`ANALYSIS_CONCURRENCY=4`) and Ollama serves them in parallel (`OLLAMA_NUM_PARALLEL=4`,
user environment variable). The owner approved these numbers on 5 Dec 2026 and 4 is now the
default; set `ANALYSIS_CONCURRENCY=1` to go back to one call at a time. Same laptop, models and
prompts as the baseline; code at `08b131c`.

### Time per analysis

| Records | Data set | Before (one call at a time) | After (4 at once) | Faster |
|---|---|---|---|---|
| 1,585 (~2k) | Evaluation (Zenodo reviews) | 16.1-20.4 min | **8.4 min** | 1.9-2.4x |
| 10,000 | Synthetic Brindlewick feedback (generated) | 154.8 min | **54.9 min** | 2.8x |

### 10,000 records, per stage

| Stage | Before | After | Rate after |
|---|---|---|---|
| Embed | 6.5 min | 5.9 min | 1,657 records/min |
| Classify (CP-02) | 123 min (81 records/min) | 39.6 min | 252 records/min |
| Themes (cluster, statistics, CP-03 naming) | 2.4 min | 1.5 min | 6,661 records/min |
| Requests (CP-04 for 2,330-2,345 asks) | 22.0 min | 7.6 min | 305 asks/min |
| **Total** | **154.8 min** | **54.9 min** | |

Import of the same 10,000 rows (four JSON Lines files, one per source) takes about 5 minutes
either way, almost all of it masking. Classification is still about 72% of the run. The
synthetic records classify more slowly than the Zenodo reviews (81 against about 115 a minute
before the change) because tickets and call notes are longer. Model time (the sum of all call
durations, 195 min) is now well above wall time: each call takes a little longer, but four
run together.

### Accuracy held (rule: no F1 drops by more than 0.02)

| Measure | Before | After (concurrency 4) |
|---|---|---|
| Zenodo issue F1 | 0.89 (P 0.85, R 0.93) | 0.89 (P 0.85, R 0.93) |
| Zenodo feature-request F1 | 0.86 (P 0.97, R 0.77) | 0.86 (P 0.97, R 0.77) |
| Synthetic issue F1 (indicative) | 0.91 | 0.91 |
| Synthetic feature-request F1 (indicative) | 0.80 | 0.79 |
| Synthetic theme purity / coverage | 0.99 / 0.69 | 0.99 / 0.69 |

Results are not identical run to run, because the model samples. The differences are within a
few records: on Zenodo, 2 more false negatives for issues and 2 more false positives for
requests.

### Tried and not kept, or not measured

- **Compact CP-02 output (short codes):** saved only about 6% of tokens on a 50-record
  sample, and agreed with the current output on 42 of 50 records. Dropped; CP-02 stays at
  1.0.0.
- **Flash attention** and **embedding batch size**: measured on 5 Dec 2026, not adopted (next
  section).
- **Classifier-first routing** (D04) would cut CP-02 calls the most; it can be improved with reviewed labels from the Review page
  (IMP-40).

A 10,000-record analysis now finishes in under an hour on this laptop. Getting near 15 minutes
would need fewer model calls (classifier-first routing) rather than more parallelism. With 4
calls at once, the total call time is already about 1.4 times the sequential total, so the GPU
is close to full. More than 4 was not measured.

## Flash attention and embedding batch size (5 Dec 2026)

Measured at concurrency 4, with the same laptop, models and prompts, on code at `4211ca3`. The
rule was to adopt a change only if it makes analysis faster and Zenodo F1 stays within 0.02.
**Neither change was adopted.** Ollama stays on its default (flash attention off) and the embed
step keeps batches of 64.

### Flash attention (`OLLAMA_FLASH_ATTENTION=1`)

| Records | Data set | Off | On |
|---|---|---|---|
| 1,585 (~2k) | Evaluation (Zenodo reviews), re-run | 8.4 min | 8.0 min |
| 10,000 | Synthetic Brindlewick feedback (generated), first run | 54.9 min | 54.8 min |

| 10,000 records, per stage | Off | On |
|---|---|---|
| Embed | 1,657 records/min (5.9 min) | 2,847 records/min (3.4 min) |
| Classify (CP-02) | 252 records/min | 247 records/min |
| Themes | 6,661 records/min | 4,342 records/min |
| Requests (CP-04) | 305 asks/min | 279 asks/min |
| Model time (sum of call durations) | 195 min | 182 min |

| Accuracy (Zenodo, 2k run) | Off | On |
|---|---|---|
| Issue F1 | 0.88 (P 0.84, R 0.92) | 0.88 (P 0.85, R 0.92) |
| Feature-request F1 | 0.86 (P 0.97, R 0.77) | 0.86 (P 0.97, R 0.78) |

Accuracy holds, but wall time does not improve. Calls take about 7% less model time, while
classification, the stage that dominates, ran at the same rate (within run-to-run noise). The
saving on embeddings is lost again in the other stages. The 2k difference (0.4 min) is smaller
than the spread between repeat runs; a second "off" run that shared the GPU with other work took
9.1 min and is not counted. The 2k "off" figure is the 4 Dec run (`b584dc4b`), the "on" figure
is run `51a0d7e2`; the 10,000 runs are `5689b11c` (off) and `f0af1a6b` (on).

### Embedding batch size

Two runs on 2,000 masked synthetic texts (mean 110 characters), 4 calls in flight as in the
embed step, after one warm-up batch:

| Batch size | Records/min |
|---|---|
| 16 | 2,428-2,467 |
| 32 | 2,443-2,468 |
| 64 (current) | 2,406-2,444 |
| 128 | 1,521-2,448, then the embedding runner crashed |

Sizes 16 to 64 are the same within noise, and 128 or more crashes the runner (F-15), so the
batch size stays at 64. Embedding is 6-11% of a 10,000-record run either way.

### What failed along the way (F-15)

- Stopping `ollama.exe` alone leaves its `llama-server` runners running, holding GPU memory. The
  restarted server then shared the GPU with them, and calls took 30 s instead of 8 s. Stop the
  runners too (all `llama-server` processes) before restarting Ollama.
- The embedding runner sometimes drops a call ("error reading embed response: unexpected EOF"):
  on batches of 128 or more, and once on the first call after a model swap. One 10,000-record
  run failed this way in the request-ask embeddings, which had no retry. They now retry twice
  like record batches (DR-38, `4211ca3`), and the clean re-run above succeeded with no
  embedding failures.

## Classification: profile, cheap wins and CP-02 1.1.0 (5 Dec 2026)

Classification (CP-02) was the slowest stage: 72-81% of every run. It was profiled first, then
the cheap changes were screened on the Zenodo **validation** split (so the test split stays
held out), and the one candidate was measured on full runs and scored on the test split.

### Profile (before any change)

From the call records of the two current-configuration runs (concurrency 4, flash attention
off) and live probes:

| CP-02 classification | Evaluation (1,585) | 10,000 synthetic |
|---|---|---|
| Calls / records per call | 159 / 9.97 | 1,000 / 10.0 |
| Retries, one-by-one fallbacks | 0, 0 | 0, 0 |
| Prompt tokens per call (≈250 fixed system prompt + ≈35 per record) | 692 | 604 |
| Output tokens per call (≈29 per record) | 290 | 292 |
| Time per call with 4 in flight (one call alone: 5.4 s) | 9.2 s | 9.2 s |
| Share of call time: prompt reading / generation / waiting for a slot | 6% / 77% / 17% | 4% / 72% / 24% |

- **Thinking is fully off:** the reply's thinking field is empty, it has no `<think>` tags, and
  the output token count matches the JSON reply (about 3.3 characters per token).
- **The reply is indented JSON.** Ollama lays out schema-constrained JSON the same way every
  time (53 line breaks and 295 spaces per 10-record reply), whatever the prompt says; an
  instruction to write one line, a compact example turn, and `format: "json"` all gave the
  identical layout. Without a format the model writes its reasoning into the reply (F-01).
  Counted with the model's tokenizer, the same ten labels cost 289 tokens indented and 154
  compact.

### Screening on the validation split (1,587 records, 4 calls in flight)

| Variant | Time | Output tokens / record | Issue F1 | Request F1 | Same category as today |
|---|---|---|---|---|---|
| CP-02 1.0.0 (today) | 6.32 min | 29.1 | 0.909 | 0.885 | |
| Batch of 20 | 6.53 min | 29.0 | 0.912 | 0.898 | 81% |
| Shorter prompt (≈100 fewer tokens) | 6.96 min | 29.1 | 0.892 | 0.868 | 85% |
| Keyed output, batch of 10 | 3.94 min | 10.4 | 0.876 | 0.868 | 77% |
| **Keyed output, batch of 20** | **3.46 min** | 10.7 | 0.894 | 0.883 | 74% |

- A bigger batch and a shorter prompt do not help: prompt reading is only 4-6% of a call, and
  the output per record does not change. Neither was kept.
- "Keyed output" answers `{"r1": "bug_report negative", …}`: one value per record key, from a
  schema that lists every key and the 28 allowed category-sentiment values. Generation falls
  by about two thirds. At batch 10 it lost too much issue F1 (−0.033); at batch 20 it stayed
  within 0.02 and was measured on full runs.
- Two runs of the same prompt agree on only about 81-85% of categories, so CP-02 varies from
  run to run even at temperature 0; small F1 differences are within that noise.

### CP-02 1.1.0 adopted: keyed output, batches of 20 (IMP-56)

| Measure | CP-02 1.0.0 | CP-02 1.1.0 |
|---|---|---|
| Evaluation re-run (1,585 records), total | 8.4 min | **6.6 min** |
| Evaluation, classification rate | 250 records/min | 443 records/min |
| 10,000 synthetic records, total | 54.9 min | **40.5 min** |
| 10,000, classification | 39.6 min (252 records/min) | 22.8 min (438 records/min) |
| 10,000, requests (CP-04) | 7.6 min | 10.9 min (see below) |
| Zenodo **test** issue F1 | 0.882 (P 0.85, R 0.92) | 0.868 (P 0.86, R 0.87) |
| Zenodo **test** feature-request F1 | 0.857 (P 0.97, R 0.77) | 0.856 (P 0.92, R 0.80) |
| Synthetic issue F1 (indicative) | 0.91 | 0.94 |
| Synthetic feature-request F1 (indicative) | 0.79 | 0.77 |
| Synthetic theme coverage | 69% | 69% |

Both Zenodo F1 values stay within 0.02 (−0.014 and −0.001), so the change was kept under the
owner's rule. The gain is understated: during these runs the GPU itself was slower. CP-04
calls generated the same number of tokens as on 4 Dec (237 against 238) but took 9.2 s
instead of 6.7 s, which is why the requests stage grew; power mode and AC power were as
required (F-11), so laptop heat is the likely cause. Runs `764aa0ca` (Evaluation) and
`41f6c7b0` (10,000), against `b584dc4b` and `5689b11c`.

## Two-stage classification: fast classifier before CP-02 (5 Dec 2026, IMP-55)

**Result: kept behind the setting `FAST_CLASSIFIER`, off by default.** It passes the owner's
rule (Zenodo test F1 within 0.02), and it is much faster on the generated data. On real
reviews it saves little time and loses category detail, so it does not clearly win.

### What it is

- Two calibrated logistic regressions (scikit-learn `CalibratedClassifierCV`, sigmoid, 5
  folds) on the stored `qwen3-embedding:0.6b` vectors: one for category, one for sentiment.
- A record is labelled by them when both models are at least as sure as the threshold;
  every other record goes to CP-02 as before.
- Each label row stores `method` (`classifier` or `llm`) and the confidence. The record drawer
  says "Labelled by: Fast classifier, from labelled examples", and the run details show how
  many records it labelled.

**Training data** (`scripts/train_fast_classifier.py`), never the evaluation data:

- Zenodo training split (`original_12756.csv`): the 6,237 privacy bug and request rows.
  Label 2 ("privacy-irrelevant") gives no category, so those rows are left out.
- The synthetic training part: 6,981 records, 70% by a hash of the record ID, with each
  record's theme giving its category and sentiment.

**Threshold:** chosen on the Zenodo validation split (1,587 analysable records) and the
synthetic validation part, both labelled once by CP-02 1.1.0 for comparison. The Zenodo test
split (the Evaluation workspace) and the synthetic test part were never used.

### Choosing the threshold: why 0.94 and not 0.50

The first rule was the lowest threshold that kept validation F1 within 0.01 of CP-02 alone.
It chose 0.50, the bottom of the grid: only 2.5% of Zenodo validation records went to CP-02,
and validation issue F1 *rose* from 0.892 to 0.932.

That figure was misleading. Zenodo F1 only scores the rows labelled as privacy bugs or
requests. On the other half of the reviews (label 2, all kinds of feedback), the classifier
disagreed with CP-02 heavily:

| Threshold | Label-2 validation rows labelled by the classifier | Same category as CP-02 | Same issue-or-not as CP-02 | Same sentiment as CP-02 |
|---|---|---|---|---|
| 0.50 | 96% | 32% | 63% | 84% |
| 0.70 | 45% | 38% | 67% | 86% |
| 0.90 | 16% | 48% | 79% | 96% |
| 0.95 | 9% | 55% | 83% | 96% |
| 0.98 | 4% | 63% | 91% | 97% |

On those rows it called 522 of 806 records bugs and 244 feature requests, where CP-02 found
praise, questions and other topics. The real data it learned from contains only bugs and
requests.

The rule therefore gained a guard: on those unlabelled validation rows, the combined labels
must agree with CP-02 alone on issue-or-not and on request-or-not at least 98% of the time.
That gives a threshold of **0.94**:

| Validation set | Sent to CP-02 | Issue F1 (CP-02 alone) | Request F1 (CP-02 alone) | Sentiment accuracy (CP-02 alone) |
|---|---|---|---|---|
| Zenodo validation | 86% | 0.902 (0.892) | 0.885 (0.882) | not labelled |
| Synthetic validation | 11% | 0.988 (0.945) | 0.963 (0.829) | 0.968 (0.798) |

### Measured runs (threshold 0.94, 4 calls in flight)

The default runs below are from the same session, so both sides had the same GPU conditions.

| Measure | CP-02 only | With the fast classifier |
|---|---|---|
| Evaluation (1,585 Zenodo test records), total | 6.6 min (`721206ef`; also 6.6 min in `764aa0ca`) | **5.8 min** (`ee690e1c`) |
| Evaluation, classification | 219 s | 171 s |
| Evaluation, records sent to CP-02 | 100% | **87%** (205 labelled by the classifier) |
| Zenodo **test** issue F1 | 0.863 (`721206ef`), 0.868 (`764aa0ca`) | 0.886 (P 0.87, R 0.90) |
| Zenodo **test** feature-request F1 | 0.849 (`721206ef`), 0.856 (`764aa0ca`) | 0.858 (P 0.93, R 0.80) |
| 10,000 synthetic records, analysis total | 40.5 min (`41f6c7b0`) | **18.6 min** (`160301cf`) |
| 10,000, classification | 22.8 min | **3.9 min** |
| 10,000, requests (CP-04) | 10.9 min | 8.1 min |
| 10,000, records sent to CP-02 | 100% | **11%** (8,931 labelled by the classifier) |
| Synthetic **test part** issue F1 (1,482 records, indicative) | 0.926 | 0.984 |
| Synthetic **test part** feature-request F1 (indicative) | 0.747 | 0.971 |
| Synthetic theme coverage (test part) | 68% | 68% |

Two CP-02-only runs on the same records differ by 0.005-0.007 F1, so the Zenodo gain of about
0.02 is real but small. The 10,000-record run includes the 70% of records the classifier was
trained on, so it is used here for timing only; accuracy is scored on the test part alone.

### Why it is not the default

- **Little gain on real feedback.** On real reviews only 13% of records are confident enough,
  which saves 12% of the run. The large gain comes from generated text written by the same
  generator as its training data, and that set is in-distribution, so the synthetic F1 is
  optimistic.
- **Category detail is lost on real feedback.** On the Evaluation run it only ever answered
  `bug_report` (172) or `feature_request` (33). Compared with the previous CP-02 run on the
  same records, it moved 26 of CP-02's performance issues and 9 usability issues into bugs,
  and labelled 6 of 83 unlabelled reviews as bugs where CP-02 found praise. Issue-or-not
  agreement on those records was 84%, the same as CP-02 against itself (83%).
- **Its sentiment model has only seen generated text.** Zenodo has no sentiment labels, so it
  cannot be checked on real reviews. On the label-2 validation rows it accepts, it agrees with
  CP-02 on sentiment 96% of the time.

To reconsider: the classifier can be improved with reviewed labels from the Review page (they cover all categories and sentiment
on real feedback); retrain with the same script and threshold rule (IMP-40).

### Tried and not kept

- **Threshold 0.50** (the first rule): fastest, with the best Zenodo F1, but it labels most
  unlabelled reviews as bugs or requests (above). Replaced by the guarded rule.

## A smaller model for CP-02: `qwen3:1.7b` (5 Dec 2026, IMP-58, not adopted)

Only CP-02 changed model; CP-03, CP-04 and CP-06 stayed on `qwen3:4b`. Same prompt (CP-02
1.1.0), schema, retries, 4 calls in flight, fast classifier off. **Rule, fixed before
measuring:** adopt behind a setting only if issue and feature-request F1 each stay within 0.02
of `qwen3:4b` and the run is clearly faster.

| Measure | `qwen3:4b` | `qwen3:1.7b` | Difference |
|---|---|---|---|
| Zenodo **validation** split (1,587 records), CP-02 only | 3.03 min | 2.67 min | 12% faster |
| Validation issue F1 | 0.890 | 0.799 | −0.091 |
| Validation feature-request F1 | 0.881 | 0.755 | −0.126 |
| Validation category accuracy | 0.741 | 0.526 | −0.215 |
| Evaluation run (1,585 Zenodo **test** records), total | 6.2 min (`05aa73df`) | 5.1 min (`82f50e16`) | 18% faster |
| Evaluation, classification | 208 s | 169 s | 19% faster |
| Zenodo **test** issue F1 | 0.870 (P 0.86, R 0.88) | 0.818 (P 0.80, R 0.83) | **−0.052** |
| Zenodo **test** feature-request F1 | 0.858 (P 0.94, R 0.79) | 0.799 (P 0.92, R 0.71) | **−0.058** |
| 10,000 synthetic records, analysis total | 40.5 min (`41f6c7b0`) | 36.1 min (`f8558fd6`) | 11% faster |
| 10,000, classification | 22.8 min | 18.3 min | 20% faster |
| Synthetic **test part** issue F1 (1,482 records, indicative) | 0.926 | 0.858 | −0.068 |
| Synthetic **test part** feature-request F1 (indicative) | 0.747 | 0.599 | −0.148 |

**Not adopted.** Every F1 falls by 0.05 to 0.15, far outside 0.02, and the gain is small: the
whole run is 11-18% faster. The likely reason the small model is not much quicker (not
measured per call): both models emit the same short keyed output (about 10 tokens per record) and spend a similar share of each call
reading the prompt; at 4 calls in flight the GPU is already shared. On the 10,000 records it
moved bugs into performance issues (2,710 performance and 1,472 bug labels, against 1,221 and
2,236 from `qwen3:4b`) and halved the questions (394 against 825). It labelled almost as many
feature requests (2,340 against 2,356) but different ones: request precision fell from 0.67 to
0.52 on the synthetic test part, and recall from 0.79 to 0.71 on Zenodo.

Method: the validation screen called the production `classify_batch` directly; the full runs
used a temporary CP-02 model switch that the run's configuration snapshot recorded
(`classify_model`). The switch was not kept, because nothing uses it once the model fails.
The Evaluation workspace was then analysed again with the default pipeline (`05aa73df`, the
same-session `qwen3:4b` column), so its current run is the default one. The 10,000-record run
is in the workspace "Speed check: 10k synthetic, CP-02 on qwen3:1.7b (generated)"; its
`qwen3:4b` column is the earlier run `41f6c7b0`, whose GPU was, if anything, slower.

## Exact vector search within a workspace (6 Dec 2026, IMP-63)

Vector searches no longer use the shared HNSW index (dropped in migration 0013). PostgreSQL
reads one workspace's rows and sorts them by exact cosine distance, so the top results are
complete and in exact order (F-17). This measures what that costs as a workspace grows.

| Rows in the searched workspace | Warm median (6 runs) | Slowest warm run | First run |
|---|---|---|---|
| 2,000 | 8.8 ms | 12.0 ms | 35.6 ms |
| 10,000 | 35.1 ms | 40.0 ms | 80.3 ms |
| 50,000 | 165.0 ms | 194.1 ms | 263.5 ms |

Method: a scratch test (not committed) on the test database, in a throwaway schema dropped
afterwards. One `record_embeddings` table held four workspaces: 2,000, 10,000 and 50,000 rows,
plus another workspace's 50,000 rows (112,000 rows, 643 MB with TOAST). Vectors were random
1024-dimension values, then `VACUUM ANALYZE`. The query was the workspace-scoped top 10
(`WHERE workspace_id = … AND model_id = … ORDER BY embedding <=> q LIMIT 10`), under forced RLS
with the workspace bound, timed from Python over psycopg on this laptop (PostgreSQL 18.7 in
WSL2). The plan is a top-N sort over the workspace's rows. At 50,000 rows it adds one parallel
worker and reads 35,223 buffers from disk on top of 183,024 from memory, so its cold time
depends on the cache.

**What it means.** Time grows linearly, about 3.3 ms per 1,000 rows. The reference workspace
(A-05: 5,000 records) is about 20 ms, and the 10,000-record synthetic workspace about 35 ms.
Today's two product searches scan far fewer rows, because they are limited to one theme's or
request group's members: theme evidence for CP-03 and evidence order on Insights.

**Follow-up, not now.** At about 100,000 records in one workspace a search nears 0.35 s warm,
and about 0.6 s cold. If the assistant (NFR-04: first output within 2 s) or SVC-14 search
needs workspaces that size, consider an approximate index per workspace (a partial index, or
partitioning `record_embeddings` by workspace). Measure its recall against this exact scan
first.
