# QA report, v0.2.0

15 and 16 December 2026. I tested the released v0.2.0 code as a new user would: real Chrome against
the production build, fresh accounts and workspaces, plus the Evaluation workspace (1,585 records).
Every number below was measured on one laptop (RTX 4060 Laptop, 8 GB; `qwen3:4b` through Ollama).

## Verdict

**Ready for use on one machine by a small team; not yet ready to be exposed on a network.** Every
main workflow works from sign-up to an exported report, no data leaked between workspaces, and no
model output cited a record that does not exist. I found 6 major problems and no critical one. Four
are fixed and merged. Two are privacy and security changes that are coded, pass CI and
**wait for my review** ([#103], [#106]). Merge both before real customer data or a production
deployment.

## Results

| Area | Result | Key numbers |
|---|---|---|
| Sign-in, roles | Pass | 71 of 71 protected operations refuse a request without a session; Viewer refused on 23 of 23 writes, Editor on 6 of 6 Owner-only routes; locked for 15 min after 5 wrong passwords |
| Workspace isolation | Pass | 14 of 14 cross-workspace requests return 404 |
| Secrets | Pass, one gap | None in tracked files or history; production starts with a placeholder session secret until [#106] is merged |
| Masking | Gap until [#103] | Some written phone formats (such as `415-555-0142`) are stored unmasked. On 4,250 texts the fix masks 14 more phone numbers and changes 16 texts |
| Imports | Pass | 1,594 rows in about 23 s; empty, binary, wrong-column, 22 MB and 25,000-row files all get a clear message |
| Analysis | Pass | 38 records 26 s, 1,585 in 7.1 min, 10,000 in 35.9 min |
| Interruptions | Pass after fixes | Refresh, a second tab and 20 s offline are safe. With Ollama stopped, the run fails after 3 attempts (173 s), old results stay, and the next run succeeds |
| API speed (p50 / p95) | Pass | 18 / 21 ms imports, 161 / 249 ms Insights, 193 / 271 ms Priorities; slowest is the health check, 267 / 300 ms |
| Page loads | Pass | 0.94 to 2.0 s on 17 pages, including a 0.5 s idle wait |
| Generation | Pass | PRD 13 to 18 s, stories 7 to 18 s, 5 milestones 49 s, report 12 to 30 s |
| Classification accuracy | Pass | F1 0.88 for issues and 0.86 for requests on the labelled test set (0.89 and 0.86 in November) |
| Assistant | Pass | Evaluation 25 of 25, TurboTax 9 of 10; median 6.7 s and 8.6 s, slowest 14.6 s; 90 of 90 citations valid |
| Output quality | Pass, one weak spot | 189 of 189 citation markers valid and no invented numbers in PRDs, stories, milestones and reports; only 3 of 5 milestones were written, 2 fell back to a plain grouping |
| Accessibility | Pass after a fix | axe: 2 serious violations on 15 pages, now 0. Lighthouse accessibility 97 to 100. 25 of 25 keyboard stops have visible focus |
| Lighthouse performance | One slow page | Desktop 95 or more; mobile 75 to 100, lowest on Requests |
| Resources | Fits 8 GB, tightly | GPU memory peaks at 7.1 of 8.0 GiB; 8.1 MB of database per 1,000 records; web app 240 KB of compressed JavaScript |

![Dashboard on the Evaluation workspace](qa/evaluation-dashboard.png)

| A failed report (major, now fixed) | The Assistant | Connection lost (new notice) |
|---|---|---|
| ![Report not written](qa/report-not-written.png) | ![Assistant answer with cited records](qa/assistant-answer.png) | ![Notice that the server can't be reached](qa/server-unreachable.png) |

## Fixed

| Severity | Problem | Pull request |
|---|---|---|
| Major | Reports failed in 3 of 4 tries when a linked metric moved against the feedback; now 4 of 4 succeed | [#98] |
| Major | The Dashboard counted metric rows as customer feedback | [#91] |
| Major | Text contrast and inline links failed WCAG AA | [#105] |
| Major | A frontend test failed at random and blocked every pull request | [#102] |
| Major, **waiting for review** | Written phone formats stayed unmasked; product words were masked as names | [#103] |
| Major, **waiting for review** | Production accepted a placeholder session secret | [#106] |
| Minor | Import report totals, source maps in production (web app 4.3 to 1.2 MB), wording, role changes, offline notice, failure messages | [#93], [#95], [#97], [#108], [#115] |

I checked the major fixes and most minor ones again in the running app; automated tests cover the
rest. The last full run passed 13 of 13 checks, with 807 backend tests; the web app now has 169
tests.

## Still open

- **Masking and the session secret ([#103], [#106]).** Both change security behaviour, so they need
  an owner's review. Data imported before #103 is merged keeps its old masking. Importing the file
  again into the same workspace doesn't change that (the rows count as duplicates), so use a new one.
- **Requests is slow on phones ([#110]).** It draws every group at once (282 on Evaluation). Skipping
  off-screen rows cut blocking time by 14%; the table needs paging.
- **"Contact me at email" became a ranked request ([#109]).** It needs a rule for contact details.
- **A stopped worker shows as "Ready" until a job waits ([#116]).** It needs a stored heartbeat.
- **Small workspaces get no themes.** 38 records gave 6 request groups and 0 themes (finding F-12).
- **One TurboTax question still gets an incomplete answer,** as it did on 6 December.

## Next improvements

1. Review and merge #103 and #106, then release v0.2.1.
2. Page the Requests table, and add the contact-details rule and the worker heartbeat.
3. Tune theme grouping with a labelled file, so small workspaces get themes too.
4. Test on a second machine and with several people at once. This QA used one laptop and one user at
   a time, so it says nothing about load.

## How it was measured

Speed and Lighthouse scores come from 15 December with the laptop at full speed. The 16 December
checks ran on a throttled processor, so I used them only for behaviour and for the before-and-after
comparison on Requests. API figures are 30 calls per route on Evaluation. The accuracy test set is a
public, privacy-themed app review set, so its score is a guide, not a promise for other feedback.

[#91]: https://github.com/Pranay-Kumar-02/elucis-ai/pull/91
[#93]: https://github.com/Pranay-Kumar-02/elucis-ai/pull/93
[#95]: https://github.com/Pranay-Kumar-02/elucis-ai/pull/95
[#97]: https://github.com/Pranay-Kumar-02/elucis-ai/pull/97
[#98]: https://github.com/Pranay-Kumar-02/elucis-ai/pull/98
[#102]: https://github.com/Pranay-Kumar-02/elucis-ai/pull/102
[#103]: https://github.com/Pranay-Kumar-02/elucis-ai/pull/103
[#105]: https://github.com/Pranay-Kumar-02/elucis-ai/pull/105
[#106]: https://github.com/Pranay-Kumar-02/elucis-ai/pull/106
[#108]: https://github.com/Pranay-Kumar-02/elucis-ai/pull/108
[#115]: https://github.com/Pranay-Kumar-02/elucis-ai/pull/115
[#109]: https://github.com/Pranay-Kumar-02/elucis-ai/issues/109
[#110]: https://github.com/Pranay-Kumar-02/elucis-ai/issues/110
[#116]: https://github.com/Pranay-Kumar-02/elucis-ai/issues/116
