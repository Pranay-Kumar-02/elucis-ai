# User story quality check (indicative)

Generated 14 Dec 2026 14:32 UTC by `scripts/check_stories.py` on workspace "Evaluation": user stories for the 4 newest PRD drafts, written by the local model with prompt CP-06/stories (IMP-71).

Checked again by the script: every story cites a record, every marker names a record in the PRD's evidence, no number outside the PRD's facts and requirements, every part of the story and of each Given/When/Then filled. Overlap = share of the story's goal and benefit words found in the records it cites; a hint for the reviewer, not a verdict.

| PRD | Result | Time | Stories | Criteria | Stories citing a record | Markers valid | Numbers not in facts or requirements | Complete | Mean overlap | Flags |
|---|---|---|---|---|---|---|---|---|---|---|
| Account recovery after security breach | saved | 16 s | 4 | 5 | 4 of 4 | 12 of 12 | none | 4 of 4 | 0.16 | 0 |
| Fix login authentication failures post-update | saved | 10 s | 3 | 4 | 3 of 3 | 6 of 6 | none | 3 of 3 | 0.26 | 0 |
| Account recovery after security breach | saved | 10 s | 3 | 3 | 3 of 3 | 9 of 9 | none | 3 of 3 | 0.23 | 0 |
| Reduce Facebook censorship and privacy violations through transparent policy enforcement | saved | 25 s | 4 | 4 | 4 of 4 | 12 of 12 | none | 4 of 4 | 0.22 | 0 |

## First PRD's stories, as written: Account recovery after security breach

1. As a user, I want to recover a hacked account through multiple identity verification channels, so that I can verify my identity without compromising security. [E1] [E2] [E3]
   - Given user's account has been compromised, when user initiates security breach recovery flow, then user can verify identity through at least two independent channels.
   - Given user has provided initial recovery information, when user completes identity verification steps, then user regains access to their account.
2. As a user, I want to receive immediate notifications about potential account compromise, so that I can act quickly to prevent unauthorized access. [E4] [E5] [E6]
   - Given user's account is at risk of compromise, when user receives security alert notification, then user can take immediate action to secure their account.
3. As a user, I want to access step-by-step recovery instructions within the app, so that I can reclaim account without contacting external support. [E7] [E8] [E9]
   - Given user's account is locked due to security breach, when user follows in-app recovery instructions, then user successfully regains account access.
4. As a user, I want to receive 24/7 dedicated support for security breach recovery, so that I can get timely assistance without long wait times. [E10] [E2] [E3]
   - Given user's account has been compromised, when user contacts dedicated security support team, then user receives prompt assistance within 24 hours.

## How the prompt got here (14 Dec 2026, same four PRDs)

| Prompt | Saved | Why it changed |
|---|---|---|
| CP-06/stories 1.0.0 | 1 of 3 | Both "Account recovery" PRDs were refused three times for "24/7", which the PRD's own requirements contain. The rule now also allows numbers written in the requirements, which the stories restate. |
| 1.1.0 | 3 of 4 | One PRD was refused for an invented "15" (a time limit). A first story's user was the prompt's own example, word for word. |
| 1.2.0 | 4 of 4 | The example was removed and invented time limits, counts and percentages are named in the rules. The sentences read "I want recover" and "so that to regain". |
| 1.3.0 | 4 of 4 | The sentence became "I want to ..." (the model writes the verb phrase). The benefit still dropped its subject ("so that recover my account"). |
| 1.4.0 | 4 of 4 | Asking for a clause starting with "I" or "my" did not change that. |
| 1.5.0 (adopted) | 4 of 4 | The sentence became "so that I can ..." and the model writes the verb phrase after it, as it did anyway. |

Limits, as for PRDs (PRD_QUALITY.md):

- The number rule matches digits, not their meaning. A criterion "within 1 hour" would pass
  because a fact reads "rank 1 of 283", and numbers written as words ("two channels") are not
  checked. A reviewer still reads every criterion.
- A valid marker proves the record exists, not that it supports the story. The overlap column
  is a hint: low values are expected, because a story names a product change and the records
  describe the problem.
- Criteria are often generic ("when the update has been applied"). They are drafts for the team
  to sharpen; the product marks them as model-written and keeps every edit as a version.
