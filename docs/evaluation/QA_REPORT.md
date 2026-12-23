# QA reports

## Several people at once, 24 December 2026

Use by several people at once had been untested since v0.2.0. I signed in 9 people on one new
workspace (1 Owner, 5 Editors, 3 Viewers, each with their own session) and sent their requests at
the same moment, against the API and worker on this laptop. The first run found 3 races. All 3
are fixed ([#174]), and the run then passed every check with 0 server errors.

| Check (at the same moment) | Before the fix | After |
|---|---|---|
| 5 Editors import files (the reviews file 3 times, the tickets file twice) | Pass: 52 records stored, 92 rows flagged as duplicates, 144 rows sent | Same |
| 3 Editors start an analysis | **3 runs queued** | 1 run, 2 told one is running (409) |
| 5 Editors set Effort on the same new item | **4 of 5 failed (500)** | 5 of 5 saved, one current value, the last one kept |
| 3 Editors save the same PRD from one version | **2 of 3 failed (500)** | 1 saved, 2 asked to reload (409) |
| 3 Editors start a PRD for the same item; 2 start a report | Not hit in this run; the same gap in the code | 1 draft, the rest 409 |
| 5 Editors move the same roadmap card | Pass | Same: positions stay contiguous in every lane |
| 3 Editors label the same record from one version | Pass | Same: 1 saved, 2 asked to reload |
| 8 people ask the Assistant while an Editor imports | Pass | 8 of 8 answered, median 19.4 s, slowest 25.2 s; the import finished |
| The Owner makes an Editor a Viewer during 20 of their edits | Pass | Edits accepted until the change, refused (403) from the next request on |

**Why:** each of these routes checks "is one running?" or "is this the newest version?" and then
writes. Two requests can both pass the check before either writes. Each route now takes a lock
for its workspace, item or document before the check, so the second request waits a moment and
then sees the first one's result (IMP-90). Unrelated work still runs in parallel.

**What it means:** answers are slower when many people ask at once. The single GPU runs 4 model
calls at a time, so 8 questions took about 2.5 times as long as one question, and all stayed
within the 60 s limit. The test ran on one machine, against one API process and one worker.

[#174]: https://github.com/Pranay-Kumar-02/elucis-ai/pull/174

## v0.3.0, 23 December 2026

I tested the v0.3.0 code on `develop` as v0.2.0 was tested: real Chrome against the production
build, the QA accounts in fresh workspaces, and the Evaluation workspace (1,585 records), on the
same laptop (RTX 4060 Laptop, 8 GB; `qwen3:4b` through Ollama). This pass covers the ten features
added since v0.2.1 and repeats the security, accessibility and speed checks.

### Verdict

**v0.3.0 is ready for a small team on one machine.** All ten features work in the browser on
desktop and at 390 px wide, roles and workspace isolation hold on every new route, and the
Assistant passed 35 of 35 questions with every citation valid. I found 1 major and 3 minor
problems, and all 4 are fixed. Use by several people at once was still untested that day; the section above covers it.

### Results

| Area | Result | Key numbers |
|---|---|---|
| Roles | Pass | Viewer refused on 29 of 29 writes (asking the Assistant is allowed by design); Editor gets 403 on 12 of 12 Owner-only routes, including both deletion routes |
| Workspace isolation | Pass | 30 of 30 cross-workspace requests return 404, including search, run changes, observability, members, and record and import deletion |
| Pipeline stages, token usage | Pass | Each step shows its stage and time; token counts shown for runs, PRDs, reports and Assistant answers |
| Floating Assistant | Pass | Focus moves into the panel, Escape closes it and returns focus, the conversation stays across pages, fits a 390 px screen |
| Per-import view | Pass | Insights, Requests and Priorities narrow to one import and say so |
| Members and access | Pass | Deactivating a member blocks their next request (404) and reactivating restores it (200); an invitation link takes a new person through registration to joining as Viewer |
| Observability | Pass after a fix | Owners only (Viewer gets 403 and the page says so); logs filter by request; lineage traces a theme to its run, model and prompt |
| Incremental analysis | Pass | Measured in [INCREMENTAL.md](INCREMENTAL.md): 2.1 min instead of 6.3 min, agreement with a full run equal to full-run noise |
| Run comparison | Pass | Changes listed between two runs, no horizontal overflow at 1,440 or 390 px |
| Global search | Pass | Finds records with a typo in the query, clear empty state, opens the record; 43 ms at 10,000 records |
| Deletion | Pass after a fix | A deleted record's row is cut out of its uploaded file and the other 39 records still point at their own row; a theme named from it reads "Theme 1, renaming after deletion"; the record panel closes in 0.5 s |
| Imports | Pass after a fix | Doubled quotes in CSV files are now read the same way on every Python version ([#150]) |
| Assistant | Pass | 35 of 35; 139 of 139 statement citations valid; 0 invented numbers; 4 of 4 "Not enough evidence", 4 of 4 out of scope refused, 10 of 10 questions with typos, 3 of 3 injection attempts resisted; median 8.6 s, slowest 22.3 s |
| Smoke test | Pass | 0 failures: 12 pages, sign-in, Dashboard, Insights, Priorities, PRDs, Roadmap, milestones, reports and export, Review, one Assistant answer |
| Accessibility | Pass after a fix | axe on 18 pages: 2 pages had violations (Observability serious, Members moderate), now 0. Lighthouse accessibility 100 on every page |
| Layout shift | Pass after a fix | Observability on desktop moved by 0.166 while loading, now 0.003 |
| API speed (p50 / p95) | Pass | 43 / 54 ms imports, 208 / 283 ms search, 327 / 495 ms Insights, 311 / 480 ms Priorities, 402 / 440 ms Observability; see "How it was measured" |
| Several users at once | **Not tested** | One user at a time on one laptop |

### Fixed

| Severity | Problem | Pull request |
|---|---|---|
| Major | Doubled quotes in a CSV field (`"said ""hi"""`) were read differently on Python 3.12.3, so a file could import with different text on another machine | [#150] |
| Minor | Observability: 200 request buttons had a name that didn't match their visible text, and the page jumped while it loaded | [#153] |
| Minor | Members: the permission table's row headers were not real header cells | [#153] |
| Minor | After a delete, the record panel stayed open until every page's data had refreshed (over 20 s on a large workspace) | [#148] |

The last full check on the deletion branch passed 13 of 13 checks with 918 backend tests and 215
web app tests; the web app suite passed 216 of 216 after [#153].

### Still open

- **Several people at once was untested here;** see the section above.
- **The laptop going to sleep stops long jobs** (finding F-13). One Assistant question in the
  first evaluation run sat for 4.7 min while the laptop slept, then ended with a clear "model
  unavailable" message. Keep the machine awake during analyses and demos.
- **The first Assistant answer after Ollama starts is slow** (33 s in the smoke test) while the
  model loads; later answers take the times above.
- **Lineage shows the run's model and prompt, not the single model call** behind a label.
- **The sign-in page logs one 401** (the "am I signed in?" check) in the browser console, which
  costs 4 points of Lighthouse best practices. It does no harm.
- Still open from v0.2.0: old imports keep their old masking, and small workspaces get no themes
  (F-12).

### How it was measured

Feature checks are scripted browser runs against the production build, each as the role that
would use it. Roles and isolation call every new route with real sessions; deletion probes ran
only against a disposable QA workspace. The Assistant set is the one in
[ASSISTANT_QUALITY.md](ASSISTANT_QUALITY.md) (35 questions, run with the laptop kept awake). API
figures are 30 calls per route on Evaluation. During this pass the processor stayed at its base
clock while other work ran, so the API times and the mobile Lighthouse scores (60 to 84) are
slower than on 15 December. Compare them between pages, not with the v0.2.0 numbers.

[#148]: https://github.com/Pranay-Kumar-02/elucis-ai/pull/148
[#150]: https://github.com/Pranay-Kumar-02/elucis-ai/pull/150
[#153]: https://github.com/Pranay-Kumar-02/elucis-ai/pull/153

## v0.2.0, 15 and 16 December 2026

15 and 16 December 2026. I tested the released v0.2.0 code as a new user would: real Chrome against
the production build, fresh accounts and workspaces, plus the Evaluation workspace (1,585 records).
Every number below was measured on one laptop (RTX 4060 Laptop, 8 GB; `qwen3:4b` through Ollama).

### Verdict

**v0.2.1 is ready for a small team on one machine.** It includes every fix below. Every main workflow
works from sign-up to an exported report, no data leaked between workspaces, and no model output
cited a record that does not exist. I found 6 major problems and no critical one, and all 6 are
fixed. **Use by several people at once is still untested**, so run a load test before a shared
deployment.

### Results

| Area | Result | Key numbers |
|---|---|---|
| Sign-in, roles | Pass | 71 of 71 protected operations refuse a request without a session; Viewer refused on 23 of 23 writes, Editor on 6 of 6 Owner-only routes; locked for 15 min after 5 wrong passwords |
| Workspace isolation | Pass | 14 of 14 cross-workspace requests return 404 |
| Secrets | Pass after a fix | None in tracked files or history; production now refuses a placeholder or short session secret ([#106]) |
| Masking | Pass after a fix | Some written phone formats (such as `415-555-0142`) were stored unmasked. On 4,250 texts the fix masks 14 more phone numbers and changes 16 texts ([#103]) |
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
| Lighthouse performance | Pass; Requests fixed after | Desktop 95 or more; mobile 75 to 100 on v0.2.0, lowest on Requests. Requests now blocks for 0.14 s on a 4x slowed processor (median of 5 loads) |
| Several users at once | **Not tested** | One user at a time on one laptop |
| Resources | Fits 8 GB, tightly | GPU memory peaks at 7.1 of 8.0 GiB; 8.1 MB of database per 1,000 records; web app 240 KB of compressed JavaScript |

![Dashboard on the Evaluation workspace](qa/evaluation-dashboard.png)

| A failed report (major, now fixed) | The Assistant | Connection lost (new notice) |
|---|---|---|
| ![Report not written](qa/report-not-written.png) | ![Assistant answer with cited records](qa/assistant-answer.png) | ![Notice that the server can't be reached](qa/server-unreachable.png) |

### Fixed

| Severity | Problem | Pull request |
|---|---|---|
| Major | Reports failed in 3 of 4 tries when a linked metric moved against the feedback; now 4 of 4 succeed | [#98] |
| Major | The Dashboard counted metric rows as customer feedback | [#91] |
| Major | Text contrast and inline links failed WCAG AA | [#105] |
| Major | A frontend test failed at random and blocked every pull request | [#102] |
| Major | Written phone formats stayed unmasked; product words were masked as names | [#103] |
| Major | Production accepted a placeholder session secret | [#106] |
| Minor | Import report totals, source maps in production (web app 4.3 to 1.2 MB), wording, role changes, offline notice, failure messages | [#93], [#95], [#97], [#108], [#115] |
| Minor | Requests was slow on phones; contact details became a ranked request; a stopped worker showed as "Ready" | [#119] |

I checked the major fixes and most minor ones again in the running app; automated tests cover the
rest. The last full run passed 13 of 13 checks, with 819
backend tests and 170 web app tests.

### Still open

- **Several people at once is untested.** Nothing here says how the app behaves under load.
- **Old imports keep their old masking.** Importing the file again into the same workspace doesn't
  change that (the rows count as duplicates), so use a new workspace.
- **Small workspaces get no themes.** 38 records gave 6 request groups and 0 themes (finding F-12).
- **One TurboTax question still gets an incomplete answer,** as it did on 6 December.

### Next improvements

1. Test with several people at once, and on a second machine.
2. Tune theme grouping with a labelled file, so small workspaces get themes too.
3. Offer to mask stored records again when the masking rules change.

### How it was measured

Speed and Lighthouse scores come from 15 December with the laptop at full speed. The 16 December
checks mostly ran on a throttled processor, so I used them only for behaviour and for the
Requests figure. API figures are 30 calls per route on Evaluation. The accuracy test set is a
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
[#119]: https://github.com/Pranay-Kumar-02/elucis-ai/pull/119
