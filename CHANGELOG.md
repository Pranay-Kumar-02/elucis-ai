# Changelog

All notable changes to Elucis AI are listed here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- Weekly Dependabot updates for GitHub Actions, the frontend and the backend, grouped and with a 14-day cooldown (#164).

### Changed
- A new interface across the whole app in brass gold, with a light and a dark theme that follow the system until someone chooses: grouped navigation, search with Ctrl K, a new sign-in page with a live gold 3D sculpture (a still image on the sign-up page, on phones, with reduced motion and without WebGL), a dashboard that opens on the loudest pain point and shows the pipeline in eight steps, a clearer theme list and detail, and "Ask Elucis" on every page (#183).

### Fixed
- Several people at once: two analysis starts at the same moment queue one run (the other gets "already running"), simultaneous Effort edits on a new item no longer fail, two saves of a PRD from the same version keep one and ask the other to reload, and PRD, story and report starts no longer write two drafts (#172).

## [0.3.0] - 2026-12-23

### Added
- Permanent deletion for Owners: delete one record from the record panel, or remove an import with all its records and its uploaded file (type the import's name to confirm), after seeing what it affects. PRDs, reports, milestones and Assistant answers that cited them stay, with each citation shown as "Record deleted" and the statements flagged. Deleting one record cuts its row out of the uploaded file and keeps the rest; a theme name that cited it reads "Theme N, renaming after deletion" until the next analysis, and a request group titled with its words takes the ask its other records share; the audit log keeps who and when, never the deleted text (#134). Migration 0021.
- Pipeline stages on the Dashboard and the import page: each stage of an import (validate, clean, mask, duplicates, spam filter, store) and of an analysis run (spam filter, embed, classify, group, name, requests, done) with its status, the counts it stored, the time it took, and clear failure and retry states (#125). Migration 0019.
- The Assistant on every page: a button at the bottom right opens it in a side panel that keeps its conversation across pages and reloads (#126).
- Model token usage, as counted by the model server: per analysis run and stage in the run details, per PRD and report, and per Assistant answer in "How this answer was built" (#127).
- Members: deactivate and reactivate access, invitation links for people without an account (single use, 14 days, revocable), and a matrix of what each role can do, read from the server's own checks (#129). Migration 0020.
- Observability for Owners (Settings › Observability): service health, queue, the latest runs with each stage's time, failed jobs, model latency and tokens per call, this workspace's recent log lines by request ID, and a record's lineage from file to theme (#130).
- Incremental analysis: "Run again" asks the model only about records added since the last run and keeps the rest, about 3 times faster on 1,600 records with the same results as a full run; "Full re-analysis" asks about every record, and changed models or prompts always run in full (#131).
- Global search: a search box in the top bar (press "/") finds themes, request groups, PRDs and records in the workspace, tolerates misspellings ("pasword" finds "password"), and searches only masked text (#133).
- "Since the last analysis" on the Dashboard: new, growing, shrinking and gone themes and request groups compared with the previous run, each linked to its theme or group; changes within normal run-to-run variation are counted, not listed (#132).
- Insights, Requests and Priorities for one import: choose an import (or follow the links on its report page) and every count, quote and rank comes from that import's records in the latest analysis (#128).
- The Assistant reads misspelt names of themes, request groups, PRDs and metric areas as the names they are close to, and says how it read the question (#126).

### Fixed
- Observability's request buttons and the Members permission table read correctly to screen readers, and Observability no longer jumps while it loads (#152).
- Frontend tests run on half the processor cores, so tests no longer time out when the machine is busy (#146).
- CSV imports read doubled quotes (`""`) as one quote on every Python release; older releases kept both when the sniffer guessed the quoting wrongly (#149).
- The Assistant reads a typo in a count the same way as in a search, so "accnt suspended no reason, how many?" counts the matching theme (#138).
- "How many" about one theme or request group now answers with that item's own count (#126).

## [0.2.1] - 2026-12-16

Fixes from the production-readiness QA of v0.2.0 ([QA report](docs/evaluation/QA_REPORT.md)). No migration.

### Security
- Phone numbers written as `415-555-0142`, `020 7946 0958` or "call 555-0142" are masked, and product words such as "Dashboard" are no longer masked as names. Records imported earlier keep their old masking (#103).
- In production the API refuses to start with a placeholder `SESSION_SECRET` or one shorter than 32 characters (#106).
- Production builds no longer include source maps (#95).

### Fixed
- Reports are written when a linked metric moves against the feedback (#98).
- The Dashboard counts feedback imports only (#91).
- Text contrast and inline links meet WCAG AA (#105).
- Contact details no longer become a ranked feature request (#119).
- A stopped worker shows as stopped before a job waits for it (#119).
- The page says when the server can't be reached, and stays open (#115).
- Clearer import reports, import history, failure messages, role changes and scoring errors (#93, #97, #108, #115).

### Changed
- Requests shows 50 groups at a time, so the page is fast on phones (#119).

## [0.2.0] - 2026-12-15

From evidence to plans. PRDs now come with user stories, prioritisation follows the
framework your team uses, product metrics sit next to the feedback, and the Roadmap and the
new Reports page turn priorities into milestones and an executive summary. Every generated
statement still cites customer records, and every number still comes from the database.

### Added
- User stories for PRDs: "As a …, I want to …, so that I can …" with Given/When/Then
  acceptance criteria, written by the local model from the PRD's requirements and evidence.
  Every story cites records of the PRD's evidence and uses no number outside its facts and
  requirements. Stories are edited with the PRD, versioned and exported with its Markdown; a
  request group can get a PRD with its stories in one step.
- Prioritisation frameworks per workspace. An Owner chooses RICE (the default), ICE, Value vs
  Effort or weighted scoring with adjustable weights. Scores are recomputed from the same
  evidence inputs. Every score shows its formula worked out, and every change is kept as a
  version and audited. Database migration 0016.
- Project roadmap and known limitations pages in the documentation.
- Docker Compose: the database, migrations, API, worker and web app start with one command;
  Ollama stays on the host.
- Sample product analytics data (`samples/product-analytics-sample.csv`) with a README on how
  to import it.
- Product metrics (Module 3, first part): import a metrics CSV (metric, date, value and an
  optional dimension such as area). When a file repeats values already stored, you choose to
  replace or keep them; nothing is overwritten without that choice. A new Metrics page charts
  each metric by dimension with releases marked; missing values stay missing, shown as a
  break in the line and "No data" in the table. Editors register releases.
- Usage metrics on Priorities and Insights (Module 3, second part). Link an item to a metric
  and one of its dimensions. The item shows its recent usage as a small trend, and when
  feedback and usage disagree both signals are shown, never resolved, and Confidence is
  lowered one level with the reason. An Owner can turn on usage reach: linked items then take
  the metric's latest value as Reach (off by default; the other items keep counting records).
  Insights lists every linked item under "Feedback and usage". Links follow their item into
  the next analysis. Linking, unlinking and usage-reach changes are recorded in the audit
  log. Database migration 0017.
- Milestone suggestions on the Roadmap. Items in the same lane that share customer records,
  depend on each other or share a linked metric are grouped into one release, and the rest by
  priority within the lane capacity. The local model names each milestone and writes its goal
  and rationale. Every statement cites customer records, and numbers come only from the
  database. Each milestone shows its items, total effort and why they were grouped. Editors
  accept, edit or dismiss suggestions; edits are checked again and every decision is
  audited. Database migration 0018.
- Executive summary reports on a new Reports page. One click writes a report of the top pain
  points and trends, feedback and usage signals, top priorities with their framework, the
  roadmap and accepted milestones, risks and open questions. Every figure comes from the
  database and is shown in tables; the local model writes the narrative, every statement
  cites customer records and no number outside the data is allowed. Export as Markdown, or
  as PDF through the browser's print dialog.
- An output-quality evaluation across PRDs, user stories, the Assistant, milestone
  suggestions and executive summaries (`docs/evaluation/OUTPUT_QUALITY.md`), with a script
  that flags cited statements sharing no words with their cited records. The story and report
  statements a word-overlap rule would flag were read against their records and found
  supported, so that rule applies to milestones only.
- A support tickets sample file (`samples/support-tickets-sample.jsonl`) for trying the
  JSON Lines import.
- A technical report (`docs/TECHNICAL_REPORT.md`): the problem, objectives, architecture, the
  ten modules, the AI design, data and privacy, evaluation results, testing and CI,
  limitations and future work, in one document.

### Security
- Docker Compose: each client keeps its own sign-in limit behind nginx. Forwarded addresses
  are trusted from nginx only and cannot be forged, and only nginx can reach the API.

### Fixed
- The Assistant again answers "How many records were analysed?" instead of refusing it:
  repeated drafts of the same PRD in its list of workspace items no longer confuse the
  planner (each PRD title is listed once).
- The Assistant answers comparisons of two themes with each theme's record count again,
  instead of "Not enough evidence": a plan that names two or more items now reads each
  theme's details rather than only searching within it.
- Milestone suggestions no longer state goals their cited records do not support. A goal
  or rationale must share enough words with the records it cites; otherwise it is retried
  and, if it still fails, the milestone keeps its grouping without generated text.
- User stories no longer read "so that I can to …": a leading "to" in the benefit is
  dropped when stories are saved.
- Downgrading the database past migrations 0016 or 0017 now refuses while Value vs Effort
  or Weighted scoring, metric dimensions or usage reach are in use, instead of dropping that
  data: row-level security had hidden those rows from the check.
- CSV imports skip blank lines before the header row, and say how many were skipped,
  instead of rejecting the file as having an empty header.

## [0.1.0] - 2026-12-13

The first release. Everything runs on your own machine: PostgreSQL with pgvector for storage,
and local models through Ollama.

### Added
- Accounts and workspaces, with roles and row-level security so each workspace sees only its
  own data
- Imports of customer feedback from CSV and JSON Lines files, with a report for every import
- Preprocessing: cleaning, duplicate detection, and masking of personal data before any model
  sees it, with a per-workspace list of names that are never masked
- Spam and AI-instruction rules: flagged records are kept, listed on the Review page and left
  out of themes, priorities, PRDs and the Assistant
- Analysis runs: embeddings, classification, themes, request groups, statistics and trends,
  with live progress and the time left in each step
- An optional fast classifier that answers confident records before the language model (off by
  default)
- Insights dashboard, and Themes and Requests pages with linked records
- Priorities: RICE scores with every input's value and origin, and editable effort estimates
- PRDs: drafts written from masked evidence, where every statement cites its records; edits
  create versions; Markdown export
- Roadmap: Now, Next and Later lanes with drag and drop, kept across analysis runs
- Review: human labels kept apart from model output, and a JSON Lines export
- Assistant: answers questions about a workspace, and shows only statements that pass checks on
  their citations, quotes and numbers
- An optional Gemini backup for failed local calls, off by default
- Evaluation and benchmark scripts, with results under `docs/evaluation/`
- Continuous integration for the backend and the frontend
- Contributor documents: Contributing guide, Code of Conduct, Security policy with private
  vulnerability reporting, Support page and FAQ
- Documentation index, User guide, Glossary, technical design and code walkthrough
- Issue templates for bugs, feature requests and documentation, with the issue form settings
- Extra test questions for the Assistant

### Fixed
- Continuous integration pins the pgvector database image to an exact version, after an
  unpinned image moved to a new major version and failed every build

[Unreleased]: https://github.com/Pranay-Kumar-02/elucis-ai/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/Pranay-Kumar-02/elucis-ai/releases/tag/v0.3.0
[0.2.1]: https://github.com/Pranay-Kumar-02/elucis-ai/releases/tag/v0.2.1
[0.2.0]: https://github.com/Pranay-Kumar-02/elucis-ai/releases/tag/v0.2.0
[0.1.0]: https://github.com/Pranay-Kumar-02/elucis-ai/releases/tag/v0.1.0
