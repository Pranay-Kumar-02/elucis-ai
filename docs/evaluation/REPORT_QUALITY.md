# Report quality check (indicative)

Generated 15 Dec 2026 04:35 UTC by `scripts/check_reports.py` on workspace "Evaluation". The product read the figures from the database; the local model wrote the narrative of each section with prompt CP-08 (IMP-76). Every figure below is re-checked by the script, independently of the job's own checks.

## Summary

- Reports written within the rules: 3 of 3 (13, 13, 16 s each, from the click to the saved draft).
- Citation markers naming a pack record: 72 of 72.
- Cited records found in the workspace with the quoted masked text: 24 of 24.
- Statements outside the open questions without a citation: 0 of 33.
- Numbers in the narrative not among the facts: 0.
- Numbers in the facts not in the database snapshot: 0.
- Snapshot equal to the database read again (framework, priorities, pain points, roadmap lanes): yes, every report.
- Citation flags saved with the reports: 0.

## Inputs of the last report

- 288 priority items ranked by RICE; 5 pain points, 3 requests and 8 priorities in the report.
- Usage data: none, 0 linked metrics.
- Roadmap: 12 items, 0 accepted milestones; evidence pack of 8 records.

## Narrative of the last report

As written by the model, after the checks (markers name the evidence records).

### Summary

- Account security issues are the top priority with 20 customer records reporting hacked accounts that cannot be recovered. [E1] [E2]
- Facebook censorship and privacy concerns are the second most critical issue with 201 records indicating widespread user frustration. [E3] [E4]
- Login problems after updates are a significant pain point affecting 17 users, though they rank lower in severity than security issues. [E5] [E6]

### Top pain points and trends

- Account hacked and cannot recover is the most critical pain point with 20 records. [E1] [E2]
- Facebook censorship and privacy concerns is the second most critical pain point with 201 records. [E3] [E4]
- Login issues after update is the third most critical pain point with 17 records. [E5] [E6]

### Feedback and usage

(no narrative)

### Top priorities

- Account hacked and cannot recover is the top priority with a RICE score of 30 and low effort (2 person-weeks). [E1] [E2]
- Facebook censorship and privacy concerns is the second priority with a RICE score of 26.8 and moderate effort (3 person-weeks). [E3] [E4]
- Login issues after update is the third priority with a RICE score of 25.5 and low effort (2 person-weeks). [E5] [E6]

### Roadmap and milestones

- The immediate roadmap focuses on resolving account hacked and cannot recover and Facebook censorship and privacy concerns within 5 person-weeks. [E1] [E2] [E3] [E4]

### Risks

- Account suspension without clear reason may cause user churn if not addressed quickly. [E7] [E8]

### Open questions

- How will the team ensure that the account recovery process is effective for users who have been hacked?
- What specific privacy controls can be implemented to address user concerns about data tracking and censorship?

## Limits

- The checks prove that each cited record exists and that every number comes from the database; they do not prove that a record supports the statement citing it. That needs a human reading the quotes (the report shows them under each statement).
- Wording is not checked: a statement may call a count of records a count of users or customers, which the data does not say.
- One workspace, a handful of runs: indicative, not a benchmark.
