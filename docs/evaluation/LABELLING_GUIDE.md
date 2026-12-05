# Labelling guide (accuracy evaluation, milestone 2 step 8)

The sheet `labelling_sheet.csv` holds the human labels that `backend/scripts/evaluate.py` compares with Elucis AI's output. **Never fill a label you are unsure of: leave it empty and write why in `notes`.** An empty label is left out of the scores; a guessed one makes them meaningless.

## Columns

| Column | What to write | Allowed values |
|---|---|---|
| `record_id` | The record's ID in the source file (the column mapped as "Record ID" when importing). It is how the script finds Elucis AI's output for the record | Copied, never invented |
| `text` | The feedback text, copied from the source file (for the labeller's convenience; the script ignores it) | |
| `is_issue` | Does the customer report a problem with the product? | `yes`, `no`, or empty |
| `category` | The one category that fits best | `bug_report`, `feature_request`, `usability_issue`, `performance_issue`, `praise`, `question`, `other`, or empty |
| `is_feature_request` | Does the customer ask for something new or changed? | `yes`, `no`, or empty |
| `request_group` | Only for feature requests: a short name for *what* is asked. Two records asking for the same thing get exactly the same name | Free text, e.g. `dark-mode`, `export-excel` |
| `theme_group` | For the theme sample: a short name for the topic the record is about, the same name for the same topic (bugs, requests and praise alike). Leave empty if the record has no clear topic | Free text, e.g. `checkout-payment`, `login`, `export-speed` |
| `labeller` | Your initials | |
| `notes` | Anything unusual: sarcasm, two topics in one record, unsure | |

## Rules

- **Issue** = a bug (something broken or wrong), a usability problem (works but confusing or hard), or a performance problem (slow, freezing, battery). Feature requests, praise and questions are not issues, unless the text also reports a problem.
- If a record both reports a problem and asks for something, the category is the problem (same rule the model uses), and `is_feature_request` is still `yes`.
- `request_group`: decide groups by meaning, not wording ("night mode" and "dark theme" are the same group). Keep a shared list of group names in the team chat so everyone uses the same name.
- Label the text as written; don't guess what the customer meant beyond it.

## Process

1. Pick the records: for issue detection, the published test split of the approved dataset (see `DATASET_PROPOSAL.md`); for request grouping, 150 to 300 records the model or the dataset marks as feature requests; for themes, about 300 records drawn at random from the analysed records (not only the ones already in a theme), with `theme_group` filled in.
2. Two people label the same records independently, each in their own copy of the sheet.
3. Compare the two copies. Agreement is reported (Cohen's kappa) together with the accuracy figures. Disagreements are settled by discussion; the settled label goes into the final sheet and the reason into `notes`.
4. Save the final sheet as `data/evaluation/labels.csv` (git-ignored, like all data files), import the same records into an "Evaluation" workspace, run an analysis, then run the script:

```powershell
cd backend
uv run python scripts/evaluate.py --workspace "Evaluation" --labels ..\data\evaluation\labels.csv
```

The script writes `docs/evaluation/ACCURACY_REPORT.md`. It never fills in a number for which there are no labels.

## Team sheets for EXP-06

`scripts/make_labelling_sheets.py` samples 300 analysed records for themes and 200 of the model's feature-request records for request groups (448 records in all, because some are in both samples). It splits them into five batches (A to E) and makes one sheet per person: person 1 gets A + B, person 2 gets B + C, and so on, ending with E + A. That way every record is labelled by exactly two people, and each person gets about 180 records. The sheets are in `data/evaluation/labelling/` and contain no model output.

Each sheet has two extra columns. `batch` says which batch a row belongs to. `task` says what to fill in: `theme` means `theme_group`, `request` means `request_group`, and `theme + request` means both. Fill in only those columns, plus `labeller` and `notes`. Keep the file as CSV: in Excel use *Save As › CSV UTF-8*, or in Google Sheets use *Download › CSV*.

```powershell
cd backend
uv run python scripts/make_labelling_sheets.py --workspace "Evaluation" --source ..\data\evaluation\zenodo-15852840\test-import.csv --people "Name 1,Name 2,Name 3,Name 4,Name 5"
```

## Importing completed sheets into the app

An Owner or Editor can import each completed sheet on the **Review** page (*Import labelling sheet*). Its rows become people's labels, kept apart from the model's, and are tagged with the sheet ID (`sheet-1`, `sheet-2`, …) taken from the file name. Anything after the number, such as a name, is dropped. The `labeller` and `notes` columns are not stored. Rows with a wrong value or a contradiction are rejected and listed with their line number and reason. Fix them and import the same file again: rows already saved are skipped.

Where two sheets disagree on a record, it is marked *Labellers disagree* and waits for a third person to settle it on the Review page. The page also shows Cohen's kappa per field.

## Tuning with the labels (EXP-06)

`scripts/tune_clustering.py` splits the labelled records into a **tuning** part (60%) and a **held-out** part (40%) by a fixed hash, so the same labels always give the same split. It chooses settings on the tuning part only and looks at the held-out part once:

```powershell
cd backend
uv run python scripts/tune_clustering.py --workspace "Evaluation" --labels ..\data\evaluation\labels.csv
```

The report is `docs/evaluation/TUNING_REPORT.md`. It proposes settings; nothing changes in the product until the owner approves. Don't relabel records after seeing the report. That would tune the labels to the model.

