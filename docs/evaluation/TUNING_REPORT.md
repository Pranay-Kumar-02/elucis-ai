# Clustering tuning report (EXP-06, IMP-40)

Generated 28 Nov 2026 16:29 UTC by `scripts/tune_clustering.py` for workspace "Evaluation" (1585 classified records with vectors, 379 request records).

Method: every configuration clusters all records; labels only score. Selection uses the tuning part; the held-out part is evaluated once, for the chosen and the current setting. Themes: coverage ≥ 70% and purity ≥ the current setting's, then the highest ARI. Requests: the highest pairwise F1. Nothing here changes a production setting.

## Themes

**Not measured:** no `theme_group` labels for records of this run (at least two groups are needed). Label a theme sample with LABELLING_GUIDE.md.

Label-free coverage of a few settings (**no selection: coverage alone is not quality**; a setting can cover everything by merging unrelated records):

| Setting | Coverage | Themes |
|---|---|---|
| `pca=50 mcs=n/200 eom ms=default pass2=off assign=off` | 19% | 8 |
| `pca=50 mcs=n/200 leaf ms=default pass2=off assign=off` | 14% | 10 |
| `pca=50 mcs=n/200 eom ms=default pass2=on assign=off` | 43% | 72 |
| `pca=50 mcs=n/200 eom ms=default pass2=off assign=0.7` | 72% | 8 |

## Request grouping

**Not measured:** no `request_group` labels for request records of this run. Label request groups with LABELLING_GUIDE.md.
