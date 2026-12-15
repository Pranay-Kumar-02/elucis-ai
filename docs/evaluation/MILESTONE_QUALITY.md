# Milestone quality check (indicative)

Generated 15 Dec 2026 02:58 UTC by `scripts/check_milestones.py` on workspace "Evaluation", newest roadmap (12 items). The product grouped the items; the local model wrote each title, goal and rationale with prompt CP-11 (IMP-75). Every figure below is re-checked by the script, independently of the job's own checks.

## Summary

- Run: succeeded, 24 s for 5 milestones.
- Text written within the rules: 5 of 5 milestones.
- Citation markers naming a pack record: 59 of 59.
- Cited records found in the workspace with the quoted masked text: 28 of 28.
- Statements without a citation: 0.
- Statements that also name record IDs in their prose (style, not a citation error): 0 of 19.
- Numbers not among the facts or reasons: 0.
- Total effort equal to the sum of the items' efforts: 5 of 5.
- Items in the milestone's lane: 5 of 5; each item in one milestone only: yes.

## Milestones

| # | Lane | Title | Items | Effort | Written | Grouped by | Markers valid | Records real |
|---|---|---|---|---|---|---|---|---|
| 1 | Now | Fix account security and privacy violations | 2 | 5 weeks | yes | priority | 16 of 16 | 8 of 8 |
| 2 | Next | Fix login, suspension, and privacy sharing issues | 3 | 6 weeks | yes | priority | 12 of 12 | 8 of 8 |
| 3 | Later | Fix login verification failures and data privacy controls | 3 | 6 weeks | yes | priority | 12 of 12 | 3 of 3 |
| 4 | Later | Secure cloud backups with user-controlled encryption | 3 | 6 weeks | yes | priority | 7 of 7 | 3 of 3 |
| 5 | Later | Biometric login for enhanced security | 1 | 2 weeks | yes | priority | 12 of 12 | 6 of 6 |

## First written milestone, as stored: Fix account security and privacy violations

**Goal**

- Customers can recover hacked accounts without losing critical data [E1] [E2] [E3] [E4]
- Customers receive clear communication about privacy policies and censorship practices [E5] [E6] [E7] [E8]

**Why these belong together**

- All records show customers experiencing account security issues that prevent recovery, with specific mentions of lost data and inability to contact support [E1] [E2] [E3] [E4]
- Privacy concerns and censorship practices are consistently reported as critical issues affecting user trust and data safety [E5] [E6] [E7] [E8]

**How they were grouped (computed)**

- The next items by priority in Now (ranks 1, 2), grouped up to the lane capacity of 6 person-weeks.

**Facts given to the model**

- Lane: Now
- Items in this milestone: 2
- Total effort: 5 person-weeks (lane capacity 6 person-weeks)
- Account hacked and cannot recover: rank 1 of 288 by RICE score 30; 20 supporting records; effort 2 person-weeks (the default)
- Facebook censorship and privacy concerns: rank 2 of 288 by RICE score 26.8; 201 supporting records; effort 3 person-weeks (a person's estimate)

## Limits

- The checks prove that each citation names a real record and that numbers come from the facts; they do not prove that a record supports the statement. Read the goals with their quotes (the Roadmap shows them under each statement).
- One roadmap on one workspace; the grouping is computed and repeatable.
- During development (CP-11 1.0.0 to 1.2.0) `qwen3:4b` often named record IDs in the prose ("records E1-E4 show…"). A hard rule against it made one goal in five fail all retries, so the prompt asks for it and this check counts it instead of refusing.
- The model runs at temperature 0, so repeated runs on the same data give the same text; another roadmap or analysis can behave differently.
- Grouping uses shared records, declared dependencies, shared linked metrics and rank order only; it does not read the item texts.
- On this roadmap every milestone was grouped by priority: no two items in one lane share enough records, a dependency or a linked metric. The other rules are covered by the unit tests (`tests/test_milestones.py`).
