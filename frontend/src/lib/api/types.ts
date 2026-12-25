/** Response types mirroring backend Pydantic schemas (elucis/schemas, modules/ingestion). */

export type CheckStatus = "ok" | "unavailable" | "not_configured";
export type OverallStatus = "ok" | "degraded" | "unavailable";

export interface CheckOut {
  status: CheckStatus;
  latency_ms: number | null;
  detail: string | null;
}

export interface HealthOut {
  status: OverallStatus;
  service: string;
  version: string;
  checks: Record<string, CheckOut>;
}

export interface DatabaseHealthOut {
  status: CheckStatus;
  latency_ms: number | null;
  server_version: string | null;
  pgvector_version: string | null;
  database: string | null;
  role: string | null;
  detail: string | null;
}

export interface ModelRuntimeHealthOut {
  status: CheckStatus;
  latency_ms: number | null;
  ollama_version: string | null;
  models: Record<string, boolean> | null;
  detail: string | null;
}

export type SourceType =
  "review" | "ticket" | "feature_request" | "transcript" | "other" | "metrics";

export type MappingField =
  | "text"
  | "occurred_at"
  | "customer_id"
  | "rating"
  | "product_version"
  | "source_record_id"
  | "speaker"
  | "metric_name"
  | "metric_value"
  | "dimension";

export type ColumnMapping = Partial<Record<MappingField, string>>;

export interface FileInfoOut {
  input: "file" | "pasted_text";
  original_filename: string;
  size_bytes: number;
  sha256: string;
  detected_format: "csv" | "json" | "jsonl" | "txt";
  detected_encoding: string;
  csv_delimiter: string | null;
  transcript_mode: "speaker_turns" | "paragraphs" | null;
  record_count: number;
}

export interface FilePreviewOut extends FileInfoOut {
  columns: string[];
  preview_rows: string[][];
  total_rows: number;
  warnings: string[];
  source_type: SourceType;
  required_fields: MappingField[];
  suggested_mapping: ColumnMapping;
}

export interface RowErrorOut {
  row_number: number;
  segment_index: number;
  field: string | null;
  code: string;
  message: string;
}

export interface NormalizedRecordOut {
  row_number: number;
  segment_index: number;
  source_type: SourceType;
  raw_text: string;
  text_truncated: boolean;
  source_record_id: string | null;
  occurred_at: string | null;
  occurred_at_raw: string | null;
  occurred_at_missing: boolean;
  customer_ref: string | null;
  rating_raw: string | null;
  rating_value: number | null;
  rating_out_of: number | null;
  product_version_raw: string | null;
  speaker: string | null;
  metadata: Record<string, string>;
  flags: string[];
}

export interface MetricObservationOut {
  row_number: number;
  metric_name: string;
  observed_on: string;
  value: number;
  dimension: string;
  metadata: Record<string, string>;
}

export interface ValidationReportOut {
  file: FileInfoOut;
  source_type: SourceType;
  column_mapping: ColumnMapping;
  date_order: {
    order: "dmy" | "mdy";
    assumed: boolean;
  } | null;
  /** Metric files: valid rows whose metric, date and dimension already hold a value. */
  existing_overlap?: number | null;
  summary: {
    received: number;
    valid: number;
    rejected: number;
    rejected_by_code: Record<string, number>;
    flags_by_code: Record<string, number>;
    reconciled: boolean;
  };
  errors: RowErrorOut[];
  errors_truncated: boolean;
  sample_records: NormalizedRecordOut[];
  sample_metrics: MetricObservationOut[];
  warnings: string[];
}

export interface SourceInfoOut {
  kind: string;
  label: string;
  status: "implemented" | "designed";
  formats: string[];
  auth: string | null;
  requirement: string | null;
  notes: string | null;
}

// ---- Authentication and workspaces (D09 §4, API-01 to API-13) ----

export type Role = "owner" | "editor" | "viewer";

export interface UserOut {
  id: string;
  email: string;
  display_name: string | null;
  created_at: string;
}

export interface MembershipOut {
  workspace_id: string;
  workspace_name: string;
  role: Role;
}

export interface MeOut {
  user: UserOut;
  memberships: MembershipOut[];
  csrf_token: string;
}

export interface WorkspaceOut {
  id: string;
  name: string;
  description: string | null;
  product_name: string | null;
  product_description: string | null;
  target_users: string | null;
  glossary: Record<string, string>;
  role: Role;
  created_at: string;
  /** Owner's switch for the optional Gemini backup (IMP-38). */
  gemini_fallback: boolean;
  /** The server has a Gemini key configured. */
  gemini_available: boolean;
  /** Names never masked as a person's name in later imports (F-14). */
  mask_allowlist: string[];
}

export interface WorkspacePatch {
  name?: string;
  description?: string | null;
  product_name?: string | null;
  product_description?: string | null;
  target_users?: string | null;
  glossary?: Record<string, string>;
  gemini_fallback?: boolean;
  mask_allowlist?: string[] | null;
}

export interface MemberOut {
  user_id: string;
  email: string;
  display_name: string | null;
  role: Role;
  added_at: string;
  /** False when an Owner deactivated this member's access (IMP-84). */
  active: boolean;
  deactivated_at: string | null;
}

/** An open invitation (IMP-84). */
export interface InvitationOut {
  id: string;
  email: string;
  role: Role;
  created_at: string;
  expires_at: string;
  expired: boolean;
}

export interface InvitationCreatedOut {
  invitation: InvitationOut;
  /** Shown once; only a hash is kept. */
  token: string;
}

export interface InvitationPreviewOut {
  workspace_name: string;
  role: Role;
  email: string;
  invited_by: string | null;
  expires_at: string;
  email_matches: boolean;
}

/** What each role may do, read from the routes' own role checks (IMP-84). */
export interface PermissionsOut {
  roles: Role[];
  your_role: Role;
  rows: { area: string; label: string; min_role: Role }[];
}

export interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

export interface JobRef {
  job_id: string;
  resource_id: string;
  status: "queued";
}

// ---- stored files and imports (API-14 to API-18)
export interface SourceFileOut extends FilePreviewOut {
  id: string;
  duplicate_of_file: { id: string; original_filename: string; uploaded_at: string } | null;
}

export type ImportStatus =
  "queued" | "processing" | "completed" | "completed_with_errors" | "failed" | "cancelled";

/** Reconciliation snapshot at completion (D06 §10.1). */
export interface ImportReport {
  received: number;
  imported: number;
  rejected: number;
  duplicates: number;
  filtered: Record<string, number>;
  failed: number;
  reconciled: boolean;
  flags: Record<string, number>;
  pii_masked: Record<string, number>;
  date_range: { from: string | null; to: string | null };
  not_checked: string[];
  error?: string;
  /** Metric imports only (IMP-73). */
  metrics?: number;
  kept_existing?: number;
  replaced?: number;
  /** Measured by the import job (IMP-80); imports before it have none. */
  stages?: { seconds: Record<string, number>; cleaned: number; masked_records: number };
}

export type MetricOverlap = "replace" | "keep";

// ---- Product analytics (IMP-73)
export interface MetricOut {
  id: string;
  name: string;
  unit: string | null;
  observations: number;
  /** An empty string means the rows had no dimension. */
  dimensions: string[];
  first_on: string | null;
  last_on: string | null;
}

export interface ReleaseOut {
  id: string;
  version: string;
  released_on: string;
  notes: string | null;
  created_at: string;
}

export interface ReleaseIn {
  version: string;
  released_on: string;
  notes?: string | null;
}

export interface SeriesOut {
  metric: MetricOut;
  dates: string[];
  /** A null value is a gap: no value on a date another dimension has. Never filled in. */
  series: {
    dimension: string;
    points: { date: string; value: number | null }[];
    missing: number;
  }[];
  releases: ReleaseOut[];
  missing_points: number;
}

export interface ImportOut {
  id: string;
  source_type: SourceType;
  status: ImportStatus;
  original_filename: string | null;
  source_file_id: string | null;
  submitted_by: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  job_id: string | null;
  progress: { processed: number; total: number; seconds?: Record<string, number> } | null;
  error: string | null;
  report: ImportReport | null;
  attempt?: number | null;
  max_attempts?: number | null;
  retry_at?: string | null;
  /** An Owner asked to remove this import and it is in progress (IMP-89). */
  removing?: boolean;
}

export interface StoredRowErrorOut {
  id: string;
  row_number: number;
  kind: "rejected" | "failed";
  stage: string;
  field: string | null;
  code: string;
  message: string;
}

// ---- analysis runs (API-31, API-32)
export type RunStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled";

export interface RunReport {
  eligible: number;
  embedded: number;
  embedding_failed: number;
  classified: number;
  /** How many of the classified records the fast classifier labelled (IMP-55). */
  by_classifier?: number;
  unclassified: number;
  themes?: number;
  assigned?: number;
  requests?: number;
  request_records?: number;
  categories?: Record<string, number>;
  steps: string[];
  error?: string;
  /** Records deleted since this analysis ran (IMP-89); its grouping is stale. */
  deleted_records?: number;
}

/** Model tokens as the model server counted them (IMP-82). */
export interface TokenTotals {
  calls: number;
  prompt_tokens: number;
  output_tokens: number;
  /** Calls recorded without counts (timeouts, errors); not in the totals. */
  uncounted: number;
}

/** Totals plus each part: stages of a run, or prd/stories/report of a document. */
export interface TokenUsage extends TokenTotals {
  parts: Record<string, TokenTotals>;
}

export interface RunOut {
  id: string;
  status: RunStatus;
  is_current: boolean;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  job_id: string | null;
  step: string | null;
  progress: RunProgress | null;
  /** Estimated seconds left in the current step; null until the rate can be trusted. */
  remaining_seconds?: number | null;
  config: Record<string, unknown>;
  report: RunReport | null;
  error: string | null;
  /** Pipeline stages in order (IMP-80); runs before it show every stage waiting. */
  stages?: StageOut[];
  attempt?: number | null;
  max_attempts?: number | null;
  /** When a failed attempt will be retried, while the job waits. */
  retry_at?: string | null;
  tokens?: TokenUsage | null;
}

export type StageStatus = "waiting" | "running" | "done" | "retrying" | "failed";

/** One stage of an analysis run; counts are read from the database when it finished. */
export interface StageOut {
  name: string;
  status: StageStatus;
  started_at: string | null;
  finished_at: string | null;
  attempt: number | null;
  counts: Record<string, number>;
  error: string | null;
}

/** A running step's progress; counted steps also report `done` of `total`. */
export interface RunProgress {
  step?: string;
  started_at?: string;
  done?: number;
  total?: number;
  base?: number;
  at?: string;
}

export interface AnalysisStatusOut {
  analysable_records: number;
  records_since_last_run: number;
  current_run: RunOut | null;
  latest_run: RunOut | null;
}

// ---- insights (API-33, API-34, API-37, API-38, IMP-35)
/** `undated`: no record has a date, so there is no direction to tell. */
export type Trend = "up" | "flat" | "down" | "undated";

export interface WeekOut {
  week: string;
  start: string;
  n: number;
}

export interface EvidenceOut {
  record_id: string;
  text: string;
  occurred_at: string | null;
  rating: number | null;
  source_type: string;
  cited: boolean;
  /** The exact words of `text` the model cited (IMP-46); null when there are none. */
  phrase?: string | null;
}

export interface GroupStatsOut {
  record_count: number;
  known_customers: number;
  unknown_identity_records: number;
  identity_coverage: number;
  share: number;
  sentiment: Record<string, number>;
  /** Records per source type. */
  sources: Record<string, number>;
  weekly: WeekOut[];
  undated: number;
  trend: Trend;
}

export interface ThemeOut extends GroupStatsOut {
  id: string;
  name: string;
  description: string | null;
  pain_point: boolean;
  /** The larger of the issue share and the negative share; sorts themes by severity. */
  pain_share: number;
  vocal_flag: boolean | null;
  categories: Record<string, number>;
  evidence: EvidenceOut[];
}

export interface RequestOut extends GroupStatsOut {
  id: string;
  title: string;
  asks: { ask: string; n: number }[];
  low_confidence: number;
  evidence: EvidenceOut[];
}

/** Where a theme or request group stands: its rank, PRDs and roadmap lane (IMP-61). */
export interface ItemLinksOut {
  priority: { rank: number; of: number; score: number } | null;
  prds: { id: string; title: string; status: DocStatus }[];
  roadmap: { id: string; name: string; lane: RoadmapLane } | null;
}

export interface ThemeDetailOut extends ThemeOut {
  links: ItemLinksOut | null;
}

export interface RequestDetailOut extends RequestOut {
  links: ItemLinksOut | null;
}

/** One record in a list (API-26). */
export interface RecordOut {
  id: string;
  text: string;
  source_type: string;
  occurred_at: string | null;
  rating: number | null;
  category: string | null;
  sentiment: string | null;
}

export interface InsightsFilters {
  from?: string;
  to?: string;
  source_type?: string;
  /** One import's records only (IMP-83). */
  import_id?: string;
  pain_points_only?: boolean;
}

/** A finished feedback import that can scope Insights, Requests and Priorities (IMP-83). */
export interface ImportScopeOut {
  id: string;
  original_filename: string | null;
  source_type: string;
  created_at: string;
  /** Classified records of this import in the current analysis; 0 = not in it yet. */
  records: number;
}

export interface InsightsOut {
  run_id: string | null;
  run_finished_at: string | null;
  filters: Record<string, string | null>;
  records_analysed: number;
  themes: ThemeOut[];
  unassigned: number;
  pain_points: number;
  requests: RequestOut[];
  source_types: string[];
  date_range: { from: string | null; to: string | null };
}

// ---- feedback records (API-27, IMP-43)
export interface RecordDetailOut {
  id: string;
  source_type: string;
  processed_text: string | null;
  occurred_at: string | null;
  rating: number | null;
  product_version: string | null;
  customer_ref: string | null;
  identity_known: boolean;
  run_status: string | null;
  category: string | null;
  sentiment: string | null;
  sarcasm: boolean | null;
  confidence: number | null;
  /** Who set category and sentiment: "classifier" (IMP-55), "llm" or "human". */
  label_method?: string | null;
  /** The newest label a person saved on the Review page (IMP-59); model labels stay as they are. */
  human_label?: HumanLabelOut | null;
  theme_id: string | null;
  theme_name: string | null;
  /** The words of this record the theme's name cites (CP-03), an exact part of processed_text. */
  cited_phrase?: string | null;
  request_id: string | null;
  request_title: string | null;
  analysable: boolean;
  exclusion_reason: string | null;
  spam_status: string;
  spam_score: number | null;
  spam_reason?: string | null;
  duplicate_of: string | null;
  near_duplicate_of: string | null;
  pii_counts: Record<string, number>;
  import_job_id: string;
  row_number: number;
  source_record_id: string | null;
  source_filename: string | null;
  raw_text: string | null;
}

// ---- priorities (IMP-50, proposed)
export type PriorityKind = "theme" | "request";

export interface ScoreInputOut {
  value: number;
  label: string;
  /** Computed from data, entered by a person, the stated default (FR-PRI-04), or read from a
   * linked usage metric (Reach only, IMP-74). */
  origin: "data" | "person" | "default" | "usage";
  reasons: string[];
}

export interface PriorityOut {
  kind: PriorityKind;
  id: string;
  title: string;
  rank: number;
  score: number;
  formula: string;
  record_count: number;
  known_customers: number;
  sources: Record<string, number>;
  trend: Trend;
  reach: ScoreInputOut;
  impact: ScoreInputOut;
  confidence: ScoreInputOut;
  effort: ScoreInputOut & { set_at: string | null };
  /** Effort as Ease, 1 to 10: ICE and Weighted scoring only (IMP-72). */
  ease: ScoreInputOut | null;
  /** Took over the previous run's matching group: effort, history, roadmap place (IMP-54). */
  carried_over: boolean;
  /** Linked product metrics (IMP-74). */
  metrics: LinkedMetricOut[];
}

export type ScoringFramework = "rice" | "ice" | "value_effort" | "weighted";

/** Weighted scoring weights, 0 to 10 each (IMP-72). */
export interface ScoringWeights {
  reach: number;
  impact: number;
  confidence: number;
  ease: number;
}

export interface ScoringOut {
  framework: ScoringFramework;
  name: string;
  formula: string;
  weights: ScoringWeights | null;
  /** Optional usage reach (IMP-74): the metric whose linked values count users; null = records. */
  usage_reach_metric_id: string | null;
  usage_reach_metric_name: string | null;
  /** 0 while the workspace uses the default (RICE). */
  version: number;
  changed_at: string | null;
}

export interface ScoringIn {
  framework: ScoringFramework;
  weights?: ScoringWeights;
  usage_reach_metric_id?: string | null;
}

export interface PrioritiesOut {
  run_id: string | null;
  run_finished_at: string | null;
  /** Set when the ranking uses one import's records only (IMP-83). */
  import_id?: string | null;
  default_effort_weeks: number;
  /** The framework that ranked these items (IMP-72). */
  scoring: ScoringOut;
  items: PriorityOut[];
}

// ---- approval of PRDs and roadmaps (IMP-94)
export interface DecisionOut {
  id: string;
  decision: "approved" | "sent_back";
  /** The PRD version decided on; null for a roadmap. */
  version: number | null;
  content_hash: string;
  by: string;
  at: string;
  /** Why it was sent back. */
  reason: string | null;
  /** Flagged claims acknowledged with the approval. */
  acknowledged: number;
}

// ---- PRDs (IMP-51, proposed)
export type DocStatus = "generating" | "draft" | "approved" | "generation_failed";

export interface DocumentOut {
  id: string;
  title: string;
  status: DocStatus;
  source_kind: PriorityKind;
  source_title: string;
  /** False when that pain point or request group is not in the latest analysis. */
  source_in_current_run: boolean;
  current_version: number;
  /** Citation flags in the current version. */
  issues: number;
  /** The decision on the current version, if there is one. */
  last_decision: DecisionOut | null;
  created_at: string;
  updated_at: string | null;
}

export interface DocSection {
  key: string;
  title: string;
  markdown: string;
}

export interface DocIssue {
  /** Acknowledged by this ID when the version is approved. */
  id: string;
  section: string;
  kind: "unknown_citation" | "uncited_statement" | "deleted_evidence";
  detail: string;
}

export interface DocEvidence {
  code: string;
  /** Null once the record was deleted (IMP-89). */
  record_id: string | null;
  text: string;
  source_type: string;
  occurred_at: string | null;
  deleted?: boolean;
}

// ---- deletion (IMP-89)
export interface DeletionImpactOut {
  records: number;
  analysed: number;
  themes: number;
  request_groups: number;
  documents: number;
  milestones: number;
  answers: number;
  human_labels: number;
  /** Uploads changed: a record's row is cut out of its file; an import's file is deleted. */
  files: number;
  /** Theme names citing the records; they read "Theme N, renaming after deletion". */
  theme_names: number;
  /** Request group titles taken from the records' asks; another member's ask replaces them. */
  group_names: number;
}

export interface ImportImpactOut extends DeletionImpactOut {
  import_id: string;
  name: string;
  metric_observations: number;
}

export interface RecordDeletedOut {
  record_id: string;
  deleted: number;
}

export interface DocCriterion {
  given: string;
  when: string;
  then: string;
}

/** "As a <as_a>, I want <i_want>, so that <so_that>" with its evidence (IMP-71, proposed). */
export interface DocStory {
  as_a: string;
  i_want: string;
  so_that: string;
  /** Evidence markers such as E3. */
  evidence: string[];
  criteria: DocCriterion[];
}

export interface DocumentDetailOut extends DocumentOut {
  sections: DocSection[];
  stories: DocStory[];
  /** The latest request to write user stories: running, failed (nothing saved), or none. */
  stories_status: "none" | "writing" | "failed";
  stories_prompt_version: string | null;
  /** Decisions on every version, newest first. */
  decisions: DecisionOut[];
  issues_list: DocIssue[];
  evidence: DocEvidence[];
  facts: string[];
  model: string | null;
  prompt_version: string | null;
  change_note: string | null;
  tokens?: TokenUsage | null;
}

export interface DocumentEditIn {
  base_version: number;
  title: string;
  sections: { key: string; markdown: string }[];
  /** Omit to keep the current stories. */
  stories?: DocStory[];
}

// ---- Roadmap (IMP-52, proposed)
export type RoadmapLane = "now" | "next" | "later" | "unscheduled";

export interface RoadmapItemOut {
  item_id: string;
  opportunity_id: string;
  kind: PriorityKind;
  /** The theme or request group ID. */
  source_id: string;
  title: string;
  position: number;
  /** False when a later analysis replaced the item; score and rank are then null. */
  in_current_run: boolean;
  score: number | null;
  rank: number | null;
  record_count: number | null;
  effort_weeks: number;
  effort_origin: "person" | "default";
  /** Carried over from the previous run's matching group (IMP-54). */
  carried_over: boolean;
  manual_position: boolean;
  prd: { id: string; status: DocStatus } | null;
}

export interface RoadmapOut {
  id: string;
  name: string;
  status: string;
  capacity_per_lane_weeks: number;
  created_at: string;
  lanes: Record<RoadmapLane, RoadmapItemOut[]>;
  lane_weeks: Record<RoadmapLane, number>;
  /** Names the plan as it was read; sent with a decision. */
  version: string;
  /** The decision on the roadmap as it is now, if there is one. */
  last_decision: DecisionOut | null;
  decisions: DecisionOut[];
}

// ---- Milestones (IMP-75, proposed)
export type MilestoneStatus = "suggested" | "accepted" | "dismissed";

export interface MilestoneOut {
  id: string;
  status: MilestoneStatus;
  lane: "now" | "next" | "later";
  position: number;
  title: string;
  /** Markdown lines with [E3] markers; empty when the model's text failed the checks. */
  goal: string;
  rationale: string;
  /** The model wrote the title, goal and rationale. */
  written: boolean;
  edited: boolean;
  /** Why the items were grouped, computed by the product. */
  reasons: {
    kind: "shared_records" | "dependency" | "shared_metric" | "priority" | "risk";
    text: string;
  }[];
  facts: string[];
  items: {
    item_id: string;
    title: string;
    kind: PriorityKind;
    source_id: string;
    /** The item's lane now; it may have moved since the suggestion. */
    lane: RoadmapLane;
    rank: number | null;
    score: number | null;
    effort_weeks: number;
  }[];
  effort_weeks: number;
  evidence: DocEvidence[];
  issues: { section: string; kind: string; detail: string }[];
  model: string | null;
  prompt_version: string | null;
  created_at: string;
  decided_at: string | null;
}

export interface MilestonesOut {
  roadmap_id: string;
  generating: boolean;
  last_run: "succeeded" | "succeeded_with_errors" | "failed" | null;
  milestones: MilestoneOut[];
}

export interface MilestoneIn {
  status?: MilestoneStatus;
  title?: string;
  goal?: string;
  rationale?: string;
  item_ids?: string[];
}

export interface RoadmapSummaryOut {
  id: string;
  name: string;
  created_at: string;
  item_count: number;
}

export interface ProposeRoadmapIn {
  name?: string;
  capacity_per_lane_weeks?: number;
  limit?: number;
}

// ---- review queue (IMP-59)
export type ReviewMethod = "llm" | "classifier";
export type ReviewStatus = "open" | "reviewed" | "all";
export type ReviewDisagreement = "issue_request" | "sentiment";

export interface ModelLabelOut {
  category: string | null;
  sentiment: string | null;
  method: string | null;
  /** The calibrated classifier's probability for this category (0-1); null on older runs. */
  agreement: number | null;
  /** How strongly the classifier contradicts the label on issue or request; above 0.5 they disagree. */
  disagreement: number | null;
  /** The classifier's probability for this sentiment; filters only, never orders. */
  sentiment_agreement: number | null;
  is_issue: boolean;
  is_request: boolean;
}

export interface HumanLabelOut {
  version: number;
  category: string;
  sentiment: string;
  is_issue: boolean;
  is_request: boolean;
  decision: "accepted" | "corrected";
  reviewed_by: string | null;
  reviewed_at: string;
}

export interface ReviewItemOut {
  record_id: string;
  text: string;
  source_type: string;
  occurred_at: string | null;
  model: ModelLabelOut;
  human: HumanLabelOut | null;
}

/** A record the spam rules excluded (IMP-67): stored and shown, analysed nowhere. */
export interface FlaggedItemOut {
  record_id: string;
  text: string | null;
  reason: string | null;
  score: number | null;
  source_type: string;
  occurred_at: string | null;
}

export interface FlaggedOut {
  items: FlaggedItemOut[];
  total: number;
}

export interface ReviewQueueOut {
  run_id: string | null;
  items: ReviewItemOut[];
  total: number;
  reviewed: number;
  next_offset: number | null;
}

export interface ReviewAlternative {
  value: string;
  probability: number;
}

export interface ReviewDetailOut extends ReviewItemOut {
  why: {
    method: string | null;
    model: string | null;
    prompt_version: string | null;
    run_id: string;
    run_finished_at: string | null;
    theme_name: string | null;
    request_title: string | null;
    classifier: Record<"category" | "sentiment", ReviewAlternative[]> | null;
    classifier_issue: number | null;
    classifier_request: number | null;
  };
  history: HumanLabelOut[];
}

export interface LabelIn {
  base_version: number;
  category: string;
  sentiment: string;
  is_issue: boolean;
  is_request: boolean;
}

export interface ReviewFilters {
  category: string;
  method: "" | ReviewMethod;
  disagreement: "" | ReviewDisagreement;
  status: ReviewStatus;
}

// ---- assistant (API-74 to API-77, IMP-64)
export interface ChatSessionOut {
  id: string;
  title: string | null;
  created_at: string;
  last_active_at: string;
}

export interface ChatCitation {
  code: string;
  /** Null once the record was deleted (IMP-89). */
  record_id: string | null;
}

export interface ChatStatement {
  index: number;
  text: string;
  quote: string | null;
  citations: ChatCitation[];
  /** A record it cited was deleted since (IMP-89). */
  evidence_lost?: boolean;
}

export interface ChatEvidence {
  code: string;
  /** Null once the record was deleted (IMP-89). */
  record_id: string | null;
  text: string;
  source_type: string;
  occurred_at: string | null;
  /** The exact phrase a statement quoted from this record, for the highlight. */
  phrase: string | null;
  cited: boolean;
  deleted?: boolean;
}

export interface ChatChartItem {
  code: string;
  kind: "theme" | "request";
  id: string;
  label: string;
  record_count?: number;
}

export interface ChatChart {
  kind: "counts" | "trend";
  items: ChatChartItem[];
  weekly?: WeekOut[];
}

export interface ChatLink {
  code: string;
  kind: "theme" | "request" | "prd";
  id: string;
  title: string;
  rank: number | null;
}

export interface ChatToolCall {
  tool_name: string;
  arguments: Record<string, unknown>;
  outcome: string;
  duration_ms: number;
  records: number;
  error: string | null;
}

export type ChatAnswerKind = "answer" | "insufficient" | "out_of_scope" | "error";

/** A checked answer, as streamed at the end and as stored on the message. */
export interface ChatAnswer {
  kind: ChatAnswerKind;
  text: string;
  statements: ChatStatement[];
  evidence: ChatEvidence[];
  chart: ChatChart | null;
  links: ChatLink[];
  insufficient: boolean;
  complete: boolean;
  incomplete_reason: string | null;
  removed: number;
  tools: ChatToolCall[];
  model_calls: {
    call_id: string;
    outcome: string;
    ms: number | null;
    model?: string;
    prompt_tokens?: number | null;
    output_tokens?: number | null;
  }[];
  tokens?: TokenUsage | null;
  timings: { total_ms: number; first_statement_ms: number | null };
  /** Misspelt words of the question read as the workspace names they are close to (IMP-81). */
  read_as?: { typed: string; read: string }[];
  model: string;
  message_id?: string;
}

export interface ChatMessageOut {
  id: string;
  role: "user" | "assistant";
  content: string;
  status: "complete" | "partial" | "failed";
  insufficient: boolean;
  feedback: "helpful" | "incorrect" | null;
  answer: ChatAnswer | null;
  created_at: string;
}

export type ChatEvent =
  | { event: "status"; data: { phase: string; label: string } }
  | {
      event: "tool";
      data: {
        tool_name: string;
        outcome: string;
        duration_ms: number;
        records: number;
        label: string;
      };
    }
  | { event: "statement"; data: ChatStatement }
  | { event: "answer"; data: ChatAnswer & { message_id: string } }
  | { event: "error"; data: { code: string; message: string; message_id?: string } };

// ---- metric links and conflicts (IMP-74)
export type MetricRelation = "positive" | "negative";

export interface LinkedMetricOut {
  link_id: string;
  metric_id: string;
  metric_name: string;
  dimension: string;
  expected_relation: MetricRelation;
  /** The metric's last dates (at most 8); null where this dimension has no value. */
  points: { date: string; value: number | null }[];
  latest_on: string | null;
  latest_value: number | null;
  /** too_few: under 3 stored values. */
  direction: "up" | "down" | "flat" | "too_few";
  change: number | null;
  share: number | null;
  /** Why feedback and this metric disagree (FR-ANA-05); both values named. */
  conflict: string | null;
}

export interface MetricLinkIn {
  kind: PriorityKind;
  item_id: string;
  metric_id: string;
  dimension: string;
  expected_relation: MetricRelation;
}

export interface MetricLinkOut extends MetricLinkIn {
  id: string;
  item_title: string | null;
  metric_name: string;
  origin: "person" | "system_suggestion";
  accepted: boolean;
  created_at: string;
}

export interface ConflictOut {
  kind: PriorityKind;
  item_id: string;
  title: string;
  rank: number;
  demand: string;
  metric: LinkedMetricOut;
}

export interface ConflictsOut {
  behaviour_data: boolean;
  message: string | null;
  items: ConflictOut[];
}

// ---- reports (IMP-76)
/** The planned lanes a report lists (unscheduled items are left out). */
export type ReportLane = Exclude<RoadmapLane, "unscheduled">;

export type ReportStatus = "generating" | "draft" | "approved" | "generation_failed";

export interface ReportOut {
  id: string;
  title: string;
  status: ReportStatus;
  current_version: number;
  issues: number;
  last_decision: DecisionOut | null;
  created_at: string;
}

/** The figures read from the database when the report was written (never from the model). */
export interface ReportSnapshot {
  generated_at: string;
  run_finished_at: string | null;
  framework: string;
  item_count: number;
  pain_points: { rank: number; title: string; records: number; trend: string }[];
  requests: { rank: number; title: string; records: number }[];
  priorities: {
    rank: number;
    kind: PriorityKind;
    title: string;
    score: number;
    effort: number;
    records: number;
  }[];
  usage: {
    behaviour_data: boolean;
    message: string | null;
    linked: {
      title: string;
      rank: number;
      metric: string;
      direction: string;
      change: number | null;
      conflict: string | null;
    }[];
    conflicts: { title: string; rank: number; demand: string; conflict: string | null }[];
  };
  roadmap: {
    name: string;
    capacity: number;
    lanes: Record<ReportLane, string[]>;
    lane_weeks: Record<ReportLane, number>;
    milestones: { title: string; lane: ReportLane; items: string[]; effort: number }[];
  } | null;
}

export interface ReportDetailOut extends ReportOut {
  snapshot: ReportSnapshot;
  sections: { key: string; title: string; markdown: string }[];
  facts: string[];
  evidence: DocEvidence[];
  issues_list: { id: string; section: string; kind: string; detail: string }[];
  decisions: DecisionOut[];
  model: string | null;
  prompt_version: string | null;
  tokens?: TokenUsage | null;
}

// ---- observability (IMP-85, proposed for D09), Owners only
export type ObservabilityWindow = "24h" | "7d" | "30d";

export interface QueueRowOut {
  job_type: string;
  queued: number;
  running: number;
}

export interface QueueOut {
  rows: QueueRowOut[];
  waiting: number;
  running: number;
  oldest_wait_seconds: number | null;
}

export interface JobErrorOut {
  job_id: string;
  job_type: string;
  status: string;
  /** The error type the worker recorded; never data. */
  error: string | null;
  attempts: number;
  max_attempts: number;
  at: string;
  run_id: string | null;
  import_id: string | null;
  stage: string | null;
  stage_error: string | null;
}

export interface ModelLatencyOut {
  call_id: string;
  model_tag: string;
  provider: string;
  calls: number;
  failed: number;
  p50_ms: number | null;
  p95_ms: number | null;
  max_ms: number | null;
  prompt_tokens: number;
  output_tokens: number;
}

export interface ObservabilityOut {
  window: ObservabilityWindow;
  since: string;
  checked_at: string;
  health: Record<string, CheckOut>;
  queue: QueueOut;
  runs: RunOut[];
  job_counts: Record<string, number>;
  errors: JobErrorOut[];
  models: ModelLatencyOut[];
}

export interface LogLineOut {
  ts: string;
  level: string;
  logger: string;
  message: string;
  request_id: string | null;
  job_id: string | null;
  fields: Record<string, unknown>;
}

export interface RouteStatsOut {
  route: string;
  requests: number;
  errors: number;
  p50_ms: number | null;
  p95_ms: number | null;
}

export interface LogsOut {
  since: string;
  capacity: number;
  lines: LogLineOut[];
  routes: RouteStatsOut[];
}

export interface RunModelOut {
  call_id: string;
  prompt_version: string | null;
  model_tag: string;
  provider: string;
  /** Calls of this model and prompt in the run. */
  calls: number;
}

export interface LineageOut {
  record: RecordDetailOut;
  stage: string;
  import_status: string | null;
  import_created_at: string | null;
  run_id: string | null;
  run_finished_at: string | null;
  /** The run's CP-02 model and prompt version, when the local model labelled the record. */
  labelled_by: RunModelOut[];
  theme_source: string | null;
  theme_probability: number | null;
}

/** What changed between a run and the run it replaced (IMP-87, proposed). */
export type ChangeStatus = "new" | "growing" | "shrinking" | "steady" | "gone";

export interface RunRefOut {
  id: string;
  finished_at: string | null;
}

export interface ChangeOut {
  kind: "theme" | "request";
  status: ChangeStatus;
  /** The group in the newer run; null when gone. */
  id: string | null;
  previous_id: string | null;
  name: string | null;
  previous_name: string | null;
  records: number;
  previous_records: number;
  share: number;
  previous_share: number;
  /** At least 5 records and two standard deviations; smaller changes are run-to-run variation. */
  significant: boolean;
  pain_point: boolean;
  matched_by: "same" | "contained" | null;
}

export interface ChangesOut {
  run: RunRefOut | null;
  previous: RunRefOut | null;
  themes: ChangeOut[];
  requests: ChangeOut[];
}

/** Global search (IMP-88, proposed). */
export interface SearchNameHit {
  id: string;
  title: string;
  /** close: at least one word matched only as a near spelling. */
  match: "exact" | "close";
  matched_in: "name" | "details";
  records: number | null;
  pain_point: boolean | null;
  status: string | null;
}

export interface SearchRecordHit {
  id: string;
  /** Masked text around the first match; never raw text. */
  snippet: string;
  source_type: string;
  occurred_at: string | null;
  theme: { id: string; name: string } | null;
}

export interface SearchOut {
  query: string;
  /** The record search's words after near spellings were read as feedback words. */
  corrected: string | null;
  run_id: string | null;
  themes: SearchNameHit[];
  requests: SearchNameHit[];
  prds: SearchNameHit[];
  records: SearchRecordHit[];
  records_total: number;
}
