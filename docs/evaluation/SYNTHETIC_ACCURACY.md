# Accuracy on synthetic data (indicative)

Generated 04 Dec 2026 15:46 UTC by `scripts/evaluate.py` from the current analysis run of workspace "Demo: synthetic SaaS feedback (generated)" (run `1b053747-c1aa-42c6-b859-df471a7e7856`, finished 02 Dec 2026 21:32 UTC, chat model `qwen3:4b`, embedding model `qwen3-embedding:0.6b`).

**Labels:** Ground truth built into the synthetic dataset for the fictional product Brindlewick (`scripts/generate_synthetic_feedback.py`, IMP-48): each record's theme, category and request flag were fixed before the local model wrote its text.

**Synthetic data: indicative only, not a real-world accuracy claim.** The text was written by `qwen3:4b`, the same model family that classifies it, from one brief per theme, so the messages are cleaner and more on-topic than real feedback and the scores are likely optimistic. Use them to compare settings and to test scale, not to promise accuracy on customers' data.

Label rows: 10000. Found in the workspace: 10000. Not classified in the run (excluded before analysis or failed): 0. Those records are left out of every score below.

## Detection

| Measure | Records | TP | FP | FN | TN | Precision | Recall | F1 | Note |
|---|---|---|---|---|---|---|---|---|---|
| Issue detection (bug, usability or performance) | 10000 | 4397 | 772 | 96 | 4735 | 0.85 | 0.98 | 0.91 |  |
| Feature-request detection (in a request group) | 10000 | 1691 | 639 | 229 | 7441 | 0.73 | 0.88 | 0.80 |  |

## Per category (CP-02)

| Category | Labelled as this | Precision | Recall | F1 |
|---|---|---|---|---|
| `bug_report` | 2401 | 0.76 | 0.89 | 0.82 |
| `feature_request` | 1920 | 0.73 | 0.88 | 0.80 |
| `usability_issue` | 1295 | 0.83 | 0.85 | 0.84 |
| `performance_issue` | 797 | 0.75 | 0.99 | 0.85 |
| `praise` | 1686 | 0.97 | 0.99 | 0.98 |
| `question` | 505 | 0.55 | 0.65 | 0.60 |
| `other` | 1396 | 1.00 | 0.17 | 0.29 |

## Coverage of themes and request groups (from the run, no labels needed)

| Measure | Value |
|---|---|
| Themes | 15 |
| Classified records in a theme | 6885 of 10000 (69%) |
| Request groups | 64 for 2330 request records |

D03 (EXP-06) asks for at least 70% of records in a theme; many groups with one or two records mean the grouping threshold is too strict (F-08, F-12).

## Feature grouping

Records with a labelled group that are in a predicted group: 1691.

| Pairwise precision | Pairwise recall | Pairwise F1 | Purity |
|---|---|---|---|
| 1.00 | 0.91 | 0.95 | 1.00 |

## Themes against the ground truth

Labelled records: 10000, in 14 true themes (including `none`, records with no specific topic). Themes found: 15.

| Coverage (labelled records in a theme) | Purity (records whose theme's majority true theme is theirs) |
|---|---|
| 0.69 | 0.99 |
