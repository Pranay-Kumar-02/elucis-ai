# Changelog

All notable changes to Elucis AI are listed here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- Docker Compose: the database, migrations, API, worker and web app start with one command;
  Ollama stays on the host

### Security
- Docker Compose: each client keeps its own sign-in limit behind nginx. Forwarded addresses
  are trusted from nginx only and cannot be forged, and only nginx can reach the API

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

[Unreleased]: https://github.com/Pranay-Kumar-02/elucis-ai/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/Pranay-Kumar-02/elucis-ai/releases/tag/v0.1.0
