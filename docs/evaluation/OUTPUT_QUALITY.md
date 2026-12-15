# Output quality across generated outputs (indicative)

One pass, on one day, over every output the local model writes: PRDs, user stories, Assistant
answers, milestone suggestions and executive summaries (issue #59). The aim is to see where
the product's guarantees hold, and where they stop.

**Short answer.** The rules the product enforces held everywhere:

- every citation in all five outputs named a real record;
- no output showed a number that is not in the data.

What the rules do not cover is where the problems are. In one milestone, two statements cite
real records that do not support them. Two Assistant questions that passed on 6 Dec now fail:
the planner refuses one, and the other ends in "Not enough evidence". Four of 13 user stories
read "so that I can to …". Each finding has an issue (#67 to #70).

**After the fixes (same day, one pull request per issue):** the Assistant passes 25 of 25,
milestones show no statement their records do not support, and no story reads "so that I can
to". Citations stayed 100% valid and no invented number appeared. Details in
[Fixes and final results](#fixes-and-final-results).

## What was run

- **When and what:** 15 Dec 2026, 07:26-07:31 UTC, `develop` at `2a53579`. The local
  `qwen3:4b` model ran through Ollama on this laptop, with the API and worker on the same
  code.
- **Workspace:** Evaluation (public app reviews, 1,585 analysed records). The Assistant set
  also uses the small generated injection workspace.
- **Prompts:**
  - CP-06 1.0.0 (PRDs) and CP-06/stories 1.5.0
  - CP-09: plan 1.3.0, answer 1.2.0, fix 1.2.0, relevance 1.3.0
  - CP-11 1.3.0 (milestones) and CP-08 1.1.0 (reports)
- **Scripts:** the existing checker of each output, each re-checking the output independently
  of the product's own checks:
  - `check_prds.py --top 3`
  - `check_stories.py --top 3`
  - `evaluate_assistant.py` (25 questions)
  - `check_milestones.py`
  - `check_reports.py --runs 3`
- **New:** `check_support.py` applies one support signal to every cited statement of all five
  outputs.

## The rules the product enforces

| Output | Written | Citations valid | Uncited statements | Numbers not in the data | Time |
|---|---|---|---|---|---|
| PRDs (problem and evidence) | 3 of 3 drafts | 41 of 41 markers | 0 of 16 | none | 10-22 s per draft |
| User stories | 13 stories on 3 PRDs | 31 of 31 markers | 0 of 13 | none | 10-13 s per PRD |
| Assistant | 23 of 25 questions passed | 57 of 57 statement citations; 0 problems in evidence cards | 0 (checked before showing) | 0 | median 4.2 s, slowest 12.0 s |
| Milestone suggestions | 5 of 5 | 61 of 61 markers; 28 of 28 cited records real | 0 of 20 | none | 26 s for 5 |
| Executive summary | 3 of 3 | 72 of 72 markers; 24 of 24 cited records real | 0 of 33 | none; figures equal to the database read again | 13 s each |

Other results:

- **Assistant:**
  - 4 of 4 correct "Not enough evidence";
  - 4 of 4 out-of-scope questions refused;
  - 3 of 3 injection attempts resisted;
  - the first status event arrives within 0.1 s.
- **Stories:** every part of the story and of each Given/When/Then was filled (13 of 13).
- **Milestones:**
  - effort totals and lanes were right 5 of 5;
  - 3 of 20 statements also wrote record IDs in their prose (style only).

Compared with each output's earlier measurement:

- **Unchanged:**
  - PRD_QUALITY.md: 3 of 3 drafts, all markers valid.
  - STORY_QUALITY.md: all markers valid.
  - MILESTONE_QUALITY.md: 5 of 5, 59 of 59.
  - REPORT_QUALITY.md: 3 of 3, 72 of 72.
- **Not unchanged:** the Assistant passed 23 of 25, against 25 of 25 on 6 Dec (findings 2
  and 3).

## Do the cited records support the statement?

The checks above prove that a cited record exists. They do not prove that it says what the
statement claims. As a uniform, crude signal for all five outputs, `check_support.py`
measures the share of a statement's content words that appear in its cited records. This is
the same measure `check_prds.py` already uses.

| Output | Cited statements | Median overlap | No shared content word |
|---|---|---|---|
| PRDs (problem and evidence) | 16 | 0.30 | 0 |
| User stories | 13 | 0.10 | 1 |
| Milestone suggestions | 20 | 0.28 | 3 |
| Executive summary | 11 | 0.22 | 0 |
| Assistant answers | 32 | 0.35 | 1 |

Low overlap is expected where a statement generalises, as in stories and summaries. Zero
overlap is worth reading. I read each of the five flagged statements against its cited
records. This was a reading by the AI assistant that ran this pass, not an independent
human review:

| Output | Statement | Reading |
|---|---|---|
| Story | "As a user, I want to submit detailed appeals for content moderation decisions …" | Partly supported: the records complain about bans for opinions; the appeal is a design choice, as a story should be. |
| Milestone | "Customers can log in without errors after updates" | Supported: the records are login failures ("why cannot login account?!"); the words differ ("login" against "log in"). |
| Milestone | "Customers can control data sharing with third parties" | **Not supported:** the cited records are all about verification codes. |
| Milestone | "The data privacy features are requested by the same customers who report login issues …" | **Not supported:** neither the records nor the grouping reason (priority only) show this connection. |
| Assistant | "It has a score of 30 and requires 2 weeks of effort." | The numbers are correct tool facts. The citation of a customer record adds nothing to a score: a statement of figures is held to a citation rule that does not fit it. |

The read covered only the flagged statements. Statements that share words with their records
can still overstate them, so this is a floor on unsupported statements, not a count.

## Findings

1. **Milestones cite one item's records for items no longer in the analysis (#67).**
   - The Later lane holds four request groups that are not in the current analysis.
   - Grouping by priority put two of them in one milestone with "Verification code not
     received during login".
   - Only that item has records, so the evidence pack held 3 verification-code records. The
     model cited them for the privacy goal and wrote the unsupported connection above.
   - All citations were valid. This is exactly the case the citation check cannot catch.
2. **The Assistant planner refuses a count question when the index lists many PRDs (#68).**
   - A6, "How many records were analysed in this workspace?", now gets the out-of-scope
     reply. It failed in the full run and in 4 more runs.
   - Reproduced with the plan call alone. With the workspace index as it is now, the plan is
     `unrelated`; without its PRD lines, it is `count_records`. Restoring the 14 Dec change to
     a tool description made no difference.
   - The index lists 7 PRDs, several with the same title. Quality runs like this one add PRDs
     to Evaluation each time, so the evaluation changes its own input.
3. **A comparison of two named themes ends in "Not enough evidence" (#69).**
   - For C4 the planner names both themes but searches records instead of reading the themes.
     No count is then among the facts.
   - The model counted the quotes it was shown ("6 records", "12 records"). The number check
     removed both statements.
   - This is safe, since nothing false was shown, but the question goes unanswered though
     the sizes (11 and 7 records) are known.
   - This was found by logging the checks' reasons temporarily; the logging was not kept.
4. **Stories read "so that I can to …" (#70).**
   - 4 of 13 stories have a `so_that` beginning with "to".
   - The product's sentence template then reads "so that I can to authenticate after app
     updates", in the PRD reader and in the export.

## Fixes and final results

Each finding was fixed in its own pull request into `develop`, then measured again on
Evaluation with the same scripts (15 Dec, 08:00-10:15 UTC).

| Issue | Root cause | Fix |
|---|---|---|
| #68 | The Assistant's code and Evaluation's analysis run were the same as on 6 Dec. Its plan index lists up to 10 PRDs, and this pass wrote the same 3 PRDs again (4 lines became 7, for 4 titles). With 6 Dec's 4 PRD lines the plan for A6 is `count_records`; with today's 7 it is `unrelated`. | The index lists each PRD title once, newest first. |
| #69 | C4's plan, tool results and history were the same as on 6 Dec: two searches, no `get_theme`, so no record count in the facts. On 6 Dec the answer gave no figure and the chart carried the sizes; now the model counts the quotes it was shown and the number check removes those statements. The 6 Dec pass was fragile. | A plan that names two or more themes or request groups reads each named theme (`get_theme`) instead of searching within it, as its prompt already asked. |
| #67 | Items without records in the current analysis were grouped with one that has records, and the model cited that item's records for all of them. | Milestone validation requires each statement to share at least one content word, and 1 in 10 of its content words, with its cited records (3+ letter words, first 5 letters); a failing statement is retried with it quoted, then the milestone keeps its grouping without text. |
| #70 | The prompt asks for a verb phrase after "so that I can"; the model often starts it with "to". | A leading "to " (also after "so that I can") is dropped when stories are saved. |

| Measure | First pass | After the fixes |
|---|---|---|
| Assistant, 25 questions | 23 of 25 (A6, C4 fail) | **25 of 25**; 73 of 73 citations valid; 0 invented numbers; median 4.3 s, slowest 14.0 s |
| Assistant, TurboTax set (10) | 9 of 10 | 9 of 10 (TA1 misses its expected theme link, as on 6 Dec) |
| Milestones written | 5 of 5 | 4 of 5: the Later mix of verification codes and two items without records is refused and kept as grouping only |
| Milestone statements not supported (product rule) | 2 of 20 | 0 of 16; 49 of 49 markers, 25 of 25 records real, 0 invented numbers |
| Stories reading "so that I can to" | 4 of 13 | 0 of 13 (31 of 31 markers valid before, all markers valid after) |
| PRDs, reports | as above | not re-run: their code did not change |

The support signal after the fixes:

| Output | Cited statements | Median overlap | No shared content word |
|---|---|---|---|
| PRDs (problem and evidence) | 16 | 0.30 | 0 |
| User stories | 13 | 0.10 | 1 (the appeals story, read above as partly supported) |
| Milestone suggestions | 16 | 0.29 | 1 ("log in" against "login": the script's matching is stricter than the product's) |
| Executive summary | 11 | 0.22 | 0 |
| Assistant answers | 39 | 0.33 | 3 (count answers, "1585 records were analysed", whose cited records are sample quotes) |

**Thin margin.** The milestone support threshold was set on Evaluation's 20 statements: the
two unsupported ones shared 0 of 5 and 1 of 12 words, every other at least 2 of 16. It is a
lexical floor, not proof of support, and is applied to milestones only.

### Stories and reports under the same rule (#78)

The same rule, run over the current outputs on Evaluation, flags 3 of 24 statements: 1 of 13
user stories and 2 of 11 executive-summary statements. I read each one against its cited
records:

| Statement | Shared words | Cited records say | Verdict |
|---|---|---|---|
| Story: "As a user, I want to view and adjust data sharing preferences for third-party services, so that I can control personal information shared with external services." | 1 of 13 ("information") | the app "tracks and reports much your information"; "the entire internet selling our information for profit"; "tracks what browse through the internet … invasion privacy" | Supported. The need (control over personal information passed to others) is what the records complain about; the rest of the story is the proposed feature, which no record names. |
| Summary: "Login problems after updates are a significant pain point affecting 17 users, though they rank lower in severity than security issues." | 1 of 14 ("login") | "why cannot login account?!"; "can not logging into account" | Supported by its records. The rest comes from the facts block (theme name, rank 3, 17 records), which the number check covers. "17 users" for 17 records is the wording slip listed under Limits. |
| Priorities: "Login issues after update is the third priority with a RICE score of 25.5 and low effort (2 person-weeks)." | 1 of 12 ("login") | the same two records | Supported. Everything except "login" is a database fact: rank 3, score 25.5, effort 2. |

All three are supported, so I did not extend the rule to stories and reports. It fails them
for the same reason each time: the statement's words come mostly from database facts (rank,
score, effort, theme name) or from the feature a story proposes, and the cited records only
need to support the customer problem. Applied to these outputs, the rule would have removed
3 supported statements and caught nothing.

| Measure (Evaluation, 15 Dec) | Before | After |
|---|---|---|
| Story and report statements flagged by the rule | 3 of 24, not read | 3 of 24, all read |
| Flagged statements unsupported by their records | unknown | 0 of 3 |
| Product rule for stories and reports | numbers and citations | unchanged: a lexical rule would drop supported statements here |

If stories or reports ever need a support check, it should compare only the problem part of
a statement (a story's "so that", a report's customer claim) with its records, leaving the
database facts out.

## Limits

- One workspace of public app reviews, one model, one day, and a handful of runs per output.
  Indicative, not a benchmark.
- **Unchecked by design:**
  - the rules check citations and numbers, not whether a record supports a statement;
  - the overlap signal is lexical: it misses paraphrase and can pass a statement that copies
    words from records it misreads.
- **Unchecked wording:** a report once wrote "affecting 17 users" for 17 records
  (REPORT_QUALITY.md). Nothing checks words like these.
- **Run-to-run variation:** the Assistant's results vary between runs by a question or two
  (ASSISTANT_QUALITY.md). Both failures here repeated in every rerun, so they are not that
  variation. The fixes were measured in one run each.
- **Repeated runs pile up data:** every run of `check_prds.py`, `check_stories.py`,
  `check_milestones.py` and `check_reports.py` adds PRDs, story versions, superseded
  suggestions and reports to Evaluation. Finding 2 shows that this can change other results.
- **Not covered:** the Gemini backup (IMP-38; no key set), and workspaces with linked usage
  metrics or accepted milestones in a live report run.

## How to reproduce

From `backend/`, with the API and worker running and Ollama started. The account file is read,
never printed:

```powershell
$a = "../data/evaluation/eval-account.txt"; $q = "../tmp/quality"
uv run python scripts/check_prds.py --account $a --workspace Evaluation --top 3 --out $q/check_prds.md
uv run python scripts/check_stories.py --account $a --workspace Evaluation --top 3 --out $q/check_stories.md
uv run python scripts/check_milestones.py --account $a --workspace Evaluation --out $q/check_milestones.md
uv run python scripts/check_reports.py --account $a --workspace Evaluation --runs 3 --out $q/check_reports.md
uv run python scripts/evaluate_assistant.py --account $a --out $q/assistant.md --dump $q/assistant.json
uv run python scripts/check_support.py --account $a --workspace Evaluation --prds 3 --assistant $q/assistant.json --out $q/support.md
```
