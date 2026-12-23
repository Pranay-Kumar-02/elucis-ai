# Incremental analysis: does it match a full run?

An incremental run (IMP-86, #131) keeps the previous run's classifications and request asks for records that are unchanged, and asks the model only about new records. Grouping, statistics and naming still run over every record, so themes and request groups are rebuilt from the whole workspace each time.

## Method

- Data: the Zenodo validation import (1,587 records after preprocessing), split in two files: part 1 has 1,192 records, part 2 has 395.
- A fresh workspace with four runs:
  1. a full run after part 1;
  2. an incremental run after part 2;
  3. a full run of the same records;
  4. a second full run, which gives the run-to-run noise of `qwen3:4b` at temperature 0.
- Compared with `backend/scripts/check_incremental.py`. Accuracy against the human labels was computed from the same runs and the Zenodo validation labels.
- Same laptop, same models (`qwen3:4b`, `qwen3-embedding:0.6b`), `ANALYSIS_CONCURRENCY=4`, on 22 Dec 2026.

## What is reused

- **Classifications.** Only whole CP-02 batches of 20 are reused, counted in the previous run's order. The CP-02 label of a record depends a little on the other records in its batch. The first attempt reused every old label, so every new batch held a different mix of records than in a full run. On the new records it then agreed with a full run 58.7% of the time, against 91.6% between two full runs. Reusing whole batches only keeps each new batch the same as it would be in a full run: the partial last batch (12 records here) is asked again with the new records.
- **Request asks** (CP-04) for records that were requests in the previous run and are requests again, except asks marked low confidence.
- Nothing is reused if the previous run failed, or if the embedding model, chat model, prompt versions, fast-classifier setting or fallback setting changed (`labels_key`). "Full re-analysis" on the Dashboard always asks the model about every record.

## Results

| Run | Mode | Time | Chat calls | Embedding calls | Labels reused | Asks reused |
|---|---|---|---|---|---|---|
| incremental | incremental | 2.1 min | 33 | 14 | 1180 | 344 |
| full | full | 6.3 min | 126 | 7 | - | - |
| full again | full | 7.6 min | 126 | 7 | - | - |

| Pair | Records in both | Category agrees | Category and sentiment agree | Themes | Theme ARI | Request groups | Request ARI | Same asks |
|---|---|---|---|---|---|---|---|---|
| incremental vs full | 1,587 | 94.2% | 92.4% | 3 / 3 | 1.000 | 290 / 290 | 0.336 | 140 of 416 |
| full vs full again | 1,587 | 94.2% | 91.2% | 3 / 3 | 1.000 | 290 / 294 | 0.343 | 137 of 413 |
| incremental vs full again | 1,587 | 93.8% | 90.9% | 3 / 3 | 1.000 | 290 / 294 | 0.354 | 140 of 416 |

- incremental vs full: most common label changes ('bug_report', 'negative') -> ('usability_issue', 'negative') (10), ('feature_request', 'negative') -> ('bug_report', 'negative') (7), ('feature_request', 'positive') -> ('feature_request', 'negative') (6), ('praise', 'positive') -> ('praise', 'negative') (6), ('other', 'negative') -> ('praise', 'negative') (6)
- full vs full again: most common label changes ('feature_request', 'positive') -> ('feature_request', 'neutral') (8), ('feature_request', 'positive') -> ('feature_request', 'negative') (7), ('praise', 'negative') -> ('other', 'negative') (7), ('feature_request', 'negative') -> ('feature_request', 'positive') (6), ('performance_issue', 'negative') -> ('bug_report', 'negative') (6)
- incremental vs full again: most common label changes ('bug_report', 'negative') -> ('usability_issue', 'negative') (10), ('praise', 'positive') -> ('praise', 'negative') (10), ('feature_request', 'negative') -> ('bug_report', 'negative') (8), ('feature_request', 'positive') -> ('feature_request', 'neutral') (8), ('usability_issue', 'negative') -> ('bug_report', 'negative') (8)

_Measured 2026-12-22 10:57 UTC._

Accuracy against the human labels (Zenodo validation set):

| Run | Issue F1 | Request F1 | Correct on the 168 labelled new records |
|---|---|---|---|
| incremental | 0.891 | 0.880 | 144 |
| full | 0.893 | 0.882 | 144 |
| full again | 0.894 | 0.878 | 145 |

On the 395 new records alone, the incremental labels agree with the full run on 93.2% (category and sentiment) and with the second full run on 94.7%. The two full runs agree on 95.2%.

## Reading

- The incremental run differs from a full run no more than two full runs differ from each other: 92.4% against 91.2% for category and sentiment, the same three themes (ARI 1.000), and request-group ARI 0.336 against 0.343. Request grouping at its current threshold moves between any two runs (F-08, F-12).
- It is 3 times faster on this data (2.1 against 6.3 and 7.6 min) and makes 33 model calls instead of 126.
- Accuracy against the human labels is unchanged.
- The incremental run is the default. "Full re-analysis" stays for when the models or prompts are suspected, and it is chosen automatically whenever `labels_key` changes.
