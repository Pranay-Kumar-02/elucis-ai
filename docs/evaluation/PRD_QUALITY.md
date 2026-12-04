# PRD quality check (indicative)

Generated 04 Dec 2026 16:59 UTC by `scripts/check_prds.py` on workspace "Evaluation": one draft for each of the top 3 priority items, written by the local model with prompt CP-06 (IMP-51).

Overlap = share of a statement's content words found in the records it cites; a hint for the reviewer, not a verdict. Every marker is checked against the evidence pack.

| Rank | Item | Result | Time | Statements | Markers valid | Flags | Mean overlap | Statements with no overlap | Sections filled |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Facebook censorship and privacy violations | draft | 17 s | 6 | 15 of 15 | 0 | 0.27 | 0 | 7 of 7 |
| 2 | Account hacked and cannot recover | draft | 16 s | 5 | 15 of 15 | 0 | 0.31 | 0 | 7 of 7 |
| 3 | Login issues after update | draft | 13 s | 6 | 12 of 12 | 0 | 0.32 | 0 | 7 of 7 |

## Reviewer's reading (by hand, 4 Dec 2026)

- **Citations.** The records behind the first draft were read against its statements. E1 (bans
  for differing opinions), E3 and E10 (information sold), and E6 (censorship and tracking)
  support what they are cited for. One statement goes further than its records: "politically
  motivated and disproportionately affect certain user groups" [E4] [E6]. E4 supports
  "politically motivated", but neither record mentions particular user groups. The citation
  check proves that a cited record exists, not that it supports the statement. A reviewer still
  reads the quotes. Since 5 Dec 2026 the reader shows them next to the statement: hovering a
  marker shows its quote, "Quotes (n)" under a statement opens the cited records' words there,
  and "Show every quote" opens them under every statement, so a whole draft can be checked in
  one pass.
- **Targets are suggestions.** The percentages in Goals and Success metrics (50%, 30%, 72
  hours) are targets the model proposes, not figures from the data. Numbers are checked only in
  Problem, Evidence and Users affected, where every number must come from the facts block.
- **Data, not product.** The Evaluation workspace holds public reviews of several social apps,
  so the drafts are written about Facebook rather than about a product of ours. On a
  workspace's own feedback the same prompt writes about that product.
- **Small sample.** Three drafts are enough to show that the loop works and that the output is
  usable; they are not a quality score. A larger check would need a reviewer rubric and more drafts.

## Possible next step: an automatic support check (not built)

A second, model-based check could ask, for each statement and each record it cites, whether
the record supports the statement, and flag "partly" or "no" answers the way unknown markers
are flagged today. It would catch overreach like the [E4] [E6] statement above. It is not built
yet, on purpose: the same small local model would be judging its own kind of output, so its
verdicts would need their own measurement (statements labelled by people, then precision and
recall of the flags) before they could be shown as a check. Until then the quotes are shown and
a person judges.

## First draft, as written: Reduce Facebook censorship and privacy violations through transparent policy enforcement

### Problem

- Users experience arbitrary censorship of content based on opinions that differ from Facebook's community standards without clear recourse [E1] [E2] [E3] [E4]
- Facebook's data tracking practices violate user privacy expectations by collecting and selling personal information without explicit consent [E1] [E3] [E4] [E10]

### Evidence

- Customers report that Facebook bans users for opinions that differ from their community standards without clear justification or recourse [E1]
- Customers describe Facebook's data tracking as a violation of privacy, with specific mentions of information being sold without consent [E3] [E10]
- Customers state that Facebook's censorship practices are politically motivated and disproportionately affect certain user groups [E4] [E6]
- Customers report that Facebook's policies are inconsistent and users face arbitrary removal of content without clear appeal processes [E5] [E7]

### Users affected

- Supporting records: 201 (reviews: 201)
- Known customers: not recorded in this data
- Trend over recent weeks: steady

All users of Facebook who engage with the platform, particularly those who share opinions outside the platform's defined community standards or who are concerned about data privacy, as the issue has been reported consistently across recent weeks.

### Goals

- Provide users with clear, transparent processes to appeal censorship decisions
- Implement user-controlled data privacy settings that prevent unauthorized data sharing
- Ensure consistent and fair application of community standards without political bias
- Reduce the number of reported privacy violations by 50% within six months

### Requirements

- Allow users to submit detailed appeals for content removal with specific evidence of the violation
- Introduce a user-controlled privacy dashboard that enables granular control over data sharing and third-party access
- Establish a transparent review process for community standards enforcement that includes user feedback mechanisms
- Provide real-time notifications when data sharing practices change without user consent

### Success metrics

- A 50% reduction in reported censorship incidents per week within six months
- A 30% increase in users who actively manage their privacy settings through the new dashboard
- A 40% decrease in negative sentiment scores related to privacy and censorship within the next quarter
- At least 70% of users who appeal censorship decisions receive a resolution within 72 hours

### Open questions

- How can we ensure that the appeal process is both efficient and fair without compromising the integrity of community standards?
- What specific data sharing practices are most frequently reported as violations by users?
- How can we balance transparency with the need for rapid content moderation during politically sensitive periods?
- What level of user control over data sharing is acceptable without negatively impacting the platform's core functionality?
