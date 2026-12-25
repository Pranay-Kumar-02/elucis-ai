import { apiEventStream, apiRequest, apiUrl, type StreamEvent } from "@/lib/api/client";
import type {
  AnalysisStatusOut,
  ChatMessageOut,
  ChatSessionOut,
  ColumnMapping,
  DatabaseHealthOut,
  DocumentDetailOut,
  DocumentEditIn,
  DocumentOut,
  FilePreviewOut,
  FlaggedOut,
  HealthOut,
  ImportOut,
  ImportScopeOut,
  InsightsFilters,
  InsightsOut,
  ImportStatus,
  JobRef,
  LineageOut,
  LogsOut,
  ObservabilityOut,
  ObservabilityWindow,
  InvitationCreatedOut,
  InvitationOut,
  InvitationPreviewOut,
  MemberOut,
  MembershipOut,
  PermissionsOut,
  ChangesOut,
  SearchOut,
  ConflictsOut,
  MeOut,
  MetricLinkIn,
  MetricLinkOut,
  MetricOut,
  MilestoneIn,
  MilestoneOut,
  MilestonesOut,
  MetricOverlap,
  ModelRuntimeHealthOut,
  Page,
  PrioritiesOut,
  PriorityKind,
  PriorityOut,
  ProposeRoadmapIn,
  ReportDetailOut,
  ReportOut,
  RecordDetailOut,
  RecordOut,
  ReleaseIn,
  ReleaseOut,
  RequestDetailOut,
  RoadmapLane,
  RoadmapOut,
  LabelIn,
  ReviewDetailOut,
  ReviewFilters,
  ReviewQueueOut,
  RoadmapSummaryOut,
  RequestOut,
  Role,
  ScoringIn,
  ScoringOut,
  SeriesOut,
  SourceFileOut,
  SourceInfoOut,
  SourceType,
  StoredRowErrorOut,
  ThemeDetailOut,
  ThemeOut,
  UserOut,
  ValidationReportOut,
  WorkspaceOut,
  WorkspacePatch,
  DeletionImpactOut,
  ImportImpactOut,
  RecordDeletedOut,
} from "@/lib/api/types";

/** Feedback comes from an uploaded file or from pasted text (FR-ING-10). */
export type SourceInput = { kind: "file"; file: File } | { kind: "text"; text: string };

function sourceForm(input: SourceInput, sourceType: SourceType, mapping?: ColumnMapping): FormData {
  const form = new FormData();
  if (input.kind === "file") form.append("file", input.file);
  else form.append("pasted_text", input.text);
  form.append("source_type", sourceType);
  if (mapping) form.append("mapping", JSON.stringify(mapping));
  return form;
}

// Health endpoints return 503 with a normal body when a dependency is down.
const HEALTH_STATUSES = [503] as const;

export const api = {
  health: (signal?: AbortSignal) =>
    apiRequest<HealthOut>("/health", {
      acceptStatuses: HEALTH_STATUSES,
      ...(signal && { signal }),
    }),
  databaseHealth: (signal?: AbortSignal) =>
    apiRequest<DatabaseHealthOut>("/health/database", {
      acceptStatuses: HEALTH_STATUSES,
      ...(signal && { signal }),
    }),
  modelRuntimeHealth: (signal?: AbortSignal) =>
    apiRequest<ModelRuntimeHealthOut>("/health/model-runtime", {
      acceptStatuses: HEALTH_STATUSES,
      ...(signal && { signal }),
    }),
  sourceAdapters: (signal?: AbortSignal) =>
    apiRequest<SourceInfoOut[]>("/dev/sources/adapters", { ...(signal && { signal }) }),
  previewSource: (input: SourceInput, sourceType: SourceType, rows = 20) =>
    apiRequest<FilePreviewOut>(`/dev/sources/preview?rows=${rows}`, {
      method: "POST",
      body: sourceForm(input, sourceType),
      timeoutMs: 60_000,
    }),
  validateSource: (input: SourceInput, sourceType: SourceType, mapping: ColumnMapping) =>
    apiRequest<ValidationReportOut>("/dev/sources/validate", {
      method: "POST",
      body: sourceForm(input, sourceType, mapping),
      timeoutMs: 120_000,
    }),

  // ---- authentication (API-01 to API-04)
  register: (body: { email: string; password: string; display_name?: string }) =>
    apiRequest<UserOut>("/auth/register", { method: "POST", body }),
  login: (body: { email: string; password: string }) =>
    apiRequest<MeOut>("/auth/login", { method: "POST", body }),
  logout: () => apiRequest<null>("/auth/logout", { method: "POST" }),
  me: (signal?: AbortSignal) => apiRequest<MeOut>("/auth/me", { ...(signal && { signal }) }),
  // ---- workspaces (API-05 to API-09)
  workspaces: (signal?: AbortSignal) =>
    apiRequest<Page<WorkspaceOut>>("/workspaces?limit=200", { ...(signal && { signal }) }),
  createWorkspace: (body: { name: string; description?: string }) =>
    apiRequest<WorkspaceOut>("/workspaces", { method: "POST", body }),
  workspace: (id: string, signal?: AbortSignal) =>
    apiRequest<WorkspaceOut>(`/workspaces/${id}`, { ...(signal && { signal }) }),
  updateWorkspace: (id: string, body: WorkspacePatch) =>
    apiRequest<WorkspaceOut>(`/workspaces/${id}`, { method: "PATCH", body }),
  deleteWorkspace: (id: string, confirmName: string, idempotencyKey: string) =>
    apiRequest<JobRef>(`/workspaces/${id}`, {
      method: "DELETE",
      body: { confirm_name: confirmName },
      headers: { "Idempotency-Key": idempotencyKey },
    }),
  // ---- members (API-10 to API-13)
  members: (id: string, signal?: AbortSignal) =>
    apiRequest<Page<MemberOut>>(`/workspaces/${id}/members?limit=200`, {
      ...(signal && { signal }),
    }),
  addMember: (id: string, body: { email: string; role: Role }) =>
    apiRequest<MemberOut>(`/workspaces/${id}/members`, { method: "POST", body }),
  changeRole: (id: string, userId: string, role: Role) =>
    apiRequest<MemberOut>(`/workspaces/${id}/members/${userId}`, {
      method: "PATCH",
      body: { role },
    }),
  removeMember: (id: string, userId: string) =>
    apiRequest<null>(`/workspaces/${id}/members/${userId}`, { method: "DELETE" }),
  setMemberActive: (id: string, userId: string, active: boolean) =>
    apiRequest<MemberOut>(
      `/workspaces/${id}/members/${userId}/${active ? "reactivate" : "deactivate"}`,
      { method: "POST" },
    ),
  // ---- invitations and permissions (IMP-84)
  invitations: (id: string, signal?: AbortSignal) =>
    apiRequest<InvitationOut[]>(`/workspaces/${id}/invitations`, { ...(signal && { signal }) }),
  createInvitation: (id: string, body: { email: string; role: Role }) =>
    apiRequest<InvitationCreatedOut>(`/workspaces/${id}/invitations`, { method: "POST", body }),
  revokeInvitation: (id: string, invitationId: string) =>
    apiRequest<null>(`/workspaces/${id}/invitations/${invitationId}`, { method: "DELETE" }),
  previewInvitation: (token: string) =>
    apiRequest<InvitationPreviewOut>("/invitations/preview", { method: "POST", body: { token } }),
  acceptInvitation: (token: string) =>
    apiRequest<MembershipOut>("/invitations/accept", { method: "POST", body: { token } }),
  permissions: (id: string, signal?: AbortSignal) =>
    apiRequest<PermissionsOut>(`/workspaces/${id}/permissions`, { ...(signal && { signal }) }),

  // ---- stored files and imports (API-14 to API-18)
  uploadFile: (ws: string, input: SourceInput, sourceType: SourceType) =>
    apiRequest<SourceFileOut>(`/workspaces/${ws}/files`, {
      method: "POST",
      body: sourceForm(input, sourceType),
      timeoutMs: 120_000,
    }),
  checkFile: (ws: string, fileId: string, sourceType: SourceType, mapping: ColumnMapping) =>
    apiRequest<ValidationReportOut>(`/workspaces/${ws}/files/${fileId}/check`, {
      method: "POST",
      body: { source_type: sourceType, column_mapping: mapping },
      timeoutMs: 120_000,
    }),
  startImport: (
    ws: string,
    body: {
      source_file_id: string;
      source_type: SourceType;
      column_mapping: ColumnMapping;
      metric_overlap?: MetricOverlap;
    },
    idempotencyKey: string,
  ) =>
    apiRequest<JobRef>(`/workspaces/${ws}/imports`, {
      method: "POST",
      body,
      headers: { "Idempotency-Key": idempotencyKey },
      timeoutMs: 120_000,
    }),
  // ---- product analytics (IMP-73)
  metrics: (ws: string, signal?: AbortSignal) =>
    apiRequest<Page<MetricOut>>(`/workspaces/${ws}/metrics`, { ...(signal && { signal }) }),
  metricSeries: (ws: string, id: string, signal?: AbortSignal) =>
    apiRequest<SeriesOut>(`/workspaces/${ws}/metrics/${id}/series`, { ...(signal && { signal }) }),
  releases: (ws: string, signal?: AbortSignal) =>
    apiRequest<Page<ReleaseOut>>(`/workspaces/${ws}/releases`, { ...(signal && { signal }) }),
  registerRelease: (ws: string, body: ReleaseIn) =>
    apiRequest<ReleaseOut>(`/workspaces/${ws}/releases`, { method: "POST", body }),
  // ---- metric links and conflicts (IMP-74)
  createMetricLink: (ws: string, body: MetricLinkIn) =>
    apiRequest<MetricLinkOut>(`/workspaces/${ws}/metric-links`, { method: "POST", body }),
  removeMetricLink: (ws: string, id: string) =>
    apiRequest<null>(`/workspaces/${ws}/metric-links/${id}`, { method: "DELETE" }),
  conflicts: (ws: string, signal?: AbortSignal) =>
    apiRequest<ConflictsOut>(`/workspaces/${ws}/insights/conflicts`, { ...(signal && { signal }) }),
  imports: (ws: string, signal?: AbortSignal, status?: ImportStatus) =>
    apiRequest<Page<ImportOut>>(
      `/workspaces/${ws}/imports?limit=50${status ? `&status=${status}` : ""}`,
      { ...(signal && { signal }) },
    ),
  importDetail: (ws: string, id: string, signal?: AbortSignal) =>
    apiRequest<ImportOut>(`/workspaces/${ws}/imports/${id}`, { ...(signal && { signal }) }),
  importErrors: (
    ws: string,
    id: string,
    filters: { kind?: string; stage?: string },
    signal?: AbortSignal,
  ) => {
    const query = new URLSearchParams({ limit: "200" });
    if (filters.kind) query.set("kind", filters.kind);
    if (filters.stage) query.set("stage", filters.stage);
    return apiRequest<Page<StoredRowErrorOut>>(
      `/workspaces/${ws}/imports/${id}/errors?${query.toString()}`,
      { ...(signal && { signal }) },
    );
  },

  // ---- analysis runs (API-31, API-32)
  analysisStatus: (ws: string, signal?: AbortSignal) =>
    apiRequest<AnalysisStatusOut>(`/workspaces/${ws}/analysis`, { ...(signal && { signal }) }),
  startAnalysis: (ws: string, idempotencyKey: string, mode: "incremental" | "full") =>
    apiRequest<JobRef>(`/workspaces/${ws}/analysis-runs`, {
      method: "POST",
      body: { mode },
      headers: { "Idempotency-Key": idempotencyKey },
      timeoutMs: 30_000,
    }),

  // ---- insights (IMP-35, API-34, API-38)
  insights: (ws: string, filters: InsightsFilters, signal?: AbortSignal) =>
    apiRequest<InsightsOut>(`/workspaces/${ws}/insights?${insightsQuery(filters)}`, {
      ...(signal && { signal }),
      timeoutMs: 60_000,
    }),
  // ---- deletion (IMP-89, Owner only)
  recordDeletionImpact: (ws: string, recordId: string, signal?: AbortSignal) =>
    apiRequest<DeletionImpactOut>(`/workspaces/${ws}/feedback/${recordId}/deletion-impact`, {
      ...(signal && { signal }),
    }),
  deleteRecord: (ws: string, recordId: string) =>
    apiRequest<RecordDeletedOut>(`/workspaces/${ws}/feedback/${recordId}`, { method: "DELETE" }),
  importDeletionImpact: (ws: string, importId: string, signal?: AbortSignal) =>
    apiRequest<ImportImpactOut>(`/workspaces/${ws}/imports/${importId}/deletion-impact`, {
      ...(signal && { signal }),
    }),
  removeImport: (ws: string, importId: string, confirmName: string, idempotencyKey: string) =>
    apiRequest<JobRef>(`/workspaces/${ws}/imports/${importId}`, {
      method: "DELETE",
      body: { confirm_name: confirmName },
      headers: { "Idempotency-Key": idempotencyKey },
    }),
  search: (ws: string, q: string, signal?: AbortSignal) =>
    apiRequest<SearchOut>(`/workspaces/${ws}/search?${new URLSearchParams({ q }).toString()}`, {
      ...(signal && { signal }),
    }),
  runChanges: (ws: string, signal?: AbortSignal) =>
    apiRequest<ChangesOut>(`/workspaces/${ws}/insights/changes`, { ...(signal && { signal }) }),
  importScopes: (ws: string, signal?: AbortSignal) =>
    apiRequest<ImportScopeOut[]>(`/workspaces/${ws}/insights/imports`, {
      ...(signal && { signal }),
    }),
  themes: (ws: string, signal?: AbortSignal) =>
    apiRequest<Page<ThemeOut>>(`/workspaces/${ws}/themes`, {
      ...(signal && { signal }),
      timeoutMs: 60_000,
    }),
  requests: (ws: string, importId?: string, signal?: AbortSignal) =>
    apiRequest<Page<RequestOut>>(`/workspaces/${ws}/requests${scoped(importId)}`, {
      ...(signal && { signal }),
      timeoutMs: 60_000,
    }),
  groupRecords: (
    ws: string,
    group: { theme_id: string } | { request_id: string },
    cursor: string | null,
    signal?: AbortSignal,
  ) => {
    const query = new URLSearchParams({ ...group, limit: "25" });
    if (cursor) query.set("cursor", cursor);
    return apiRequest<Page<RecordOut>>(`/workspaces/${ws}/feedback?${query.toString()}`, {
      ...(signal && { signal }),
    });
  },
  themeDetail: (ws: string, id: string, filters: InsightsFilters, signal?: AbortSignal) =>
    apiRequest<ThemeDetailOut>(`/workspaces/${ws}/themes/${id}?${insightsQuery(filters)}`, {
      ...(signal && { signal }),
    }),
  requestDetail: (ws: string, id: string, filters: InsightsFilters, signal?: AbortSignal) =>
    apiRequest<RequestDetailOut>(`/workspaces/${ws}/requests/${id}?${insightsQuery(filters)}`, {
      ...(signal && { signal }),
    }),

  // ---- priorities (IMP-50)
  priorities: (ws: string, importId?: string, signal?: AbortSignal) =>
    apiRequest<PrioritiesOut>(`/workspaces/${ws}/priorities${scoped(importId)}`, {
      ...(signal && { signal }),
      timeoutMs: 60_000,
    }),
  setEffort: (ws: string, kind: PriorityKind, id: string, weeks: number | null) =>
    apiRequest<PriorityOut>(`/workspaces/${ws}/priorities/${kind}/${id}/effort`, {
      method: "PUT",
      body: { weeks },
      timeoutMs: 60_000,
    }),
  setScoring: (ws: string, body: ScoringIn) =>
    apiRequest<ScoringOut>(`/workspaces/${ws}/scoring`, { method: "PUT", body }),

  // ---- PRDs (IMP-51)
  startPrd: (ws: string, kind: PriorityKind, id: string, stories = false) =>
    apiRequest<JobRef>(
      `/workspaces/${ws}/priorities/${kind}/${id}/prd${stories ? "?stories=true" : ""}`,
      { method: "POST", timeoutMs: 60_000 },
    ),
  /** User stories for a finished draft, saved as its next version (IMP-71). */
  startStories: (ws: string, id: string) =>
    apiRequest<JobRef>(`/workspaces/${ws}/documents/${id}/stories`, {
      method: "POST",
      timeoutMs: 60_000,
    }),
  documents: (ws: string, signal?: AbortSignal) =>
    apiRequest<Page<DocumentOut>>(`/workspaces/${ws}/documents`, { ...(signal && { signal }) }),
  document: (ws: string, id: string, signal?: AbortSignal) =>
    apiRequest<DocumentDetailOut>(`/workspaces/${ws}/documents/${id}`, {
      ...(signal && { signal }),
    }),
  saveDocument: (ws: string, id: string, body: DocumentEditIn) =>
    apiRequest<DocumentDetailOut>(`/workspaces/${ws}/documents/${id}`, {
      method: "PATCH",
      body,
    }),
  approveDocument: (
    ws: string,
    id: string,
    body: { version: number; acknowledged_claim_ids: string[] },
  ) =>
    apiRequest<DocumentDetailOut>(`/workspaces/${ws}/documents/${id}/approve`, {
      method: "POST",
      body,
    }),
  sendBackDocument: (ws: string, id: string, body: { version: number; reason: string }) =>
    apiRequest<DocumentDetailOut>(`/workspaces/${ws}/documents/${id}/send-back`, {
      method: "POST",
      body,
    }),
  /** A plain link: the browser downloads the Markdown with the session cookie. */
  documentExportUrl: (ws: string, id: string) => apiUrl(`/workspaces/${ws}/documents/${id}/export`),

  // ---- roadmap (IMP-52)
  roadmaps: (ws: string, signal?: AbortSignal) =>
    apiRequest<Page<RoadmapSummaryOut>>(`/workspaces/${ws}/roadmaps`, {
      ...(signal && { signal }),
    }),
  roadmap: (ws: string, id: string, signal?: AbortSignal) =>
    apiRequest<RoadmapOut>(`/workspaces/${ws}/roadmaps/${id}`, {
      ...(signal && { signal }),
      timeoutMs: 60_000,
    }),
  proposeRoadmap: (ws: string, body: ProposeRoadmapIn) =>
    apiRequest<RoadmapOut>(`/workspaces/${ws}/roadmaps`, {
      method: "POST",
      body,
      timeoutMs: 60_000,
    }),
  approveRoadmap: (ws: string, id: string, body: { version: string }) =>
    apiRequest<RoadmapOut>(`/workspaces/${ws}/roadmaps/${id}/approve`, {
      method: "POST",
      body,
      timeoutMs: 60_000,
    }),
  sendBackRoadmap: (ws: string, id: string, body: { version: string; reason: string }) =>
    apiRequest<RoadmapOut>(`/workspaces/${ws}/roadmaps/${id}/send-back`, {
      method: "POST",
      body,
      timeoutMs: 60_000,
    }),
  moveRoadmapItem: (
    ws: string,
    id: string,
    itemId: string,
    body: { lane: RoadmapLane; position: number },
  ) =>
    apiRequest<RoadmapOut>(`/workspaces/${ws}/roadmaps/${id}/items/${itemId}`, {
      method: "PATCH",
      body,
      timeoutMs: 60_000,
    }),

  milestones: (ws: string, id: string, signal?: AbortSignal) =>
    apiRequest<MilestonesOut>(`/workspaces/${ws}/roadmaps/${id}/milestones`, {
      ...(signal && { signal }),
      timeoutMs: 60_000,
    }),
  suggestMilestones: (ws: string, id: string) =>
    apiRequest<JobRef>(`/workspaces/${ws}/roadmaps/${id}/milestones`, {
      method: "POST",
      timeoutMs: 30_000,
    }),
  updateMilestone: (ws: string, id: string, milestoneId: string, body: MilestoneIn) =>
    apiRequest<MilestoneOut>(`/workspaces/${ws}/roadmaps/${id}/milestones/${milestoneId}`, {
      method: "PATCH",
      body,
      timeoutMs: 60_000,
    }),

  // ---- reports (IMP-76)
  reports: (ws: string, signal?: AbortSignal) =>
    apiRequest<Page<ReportOut>>(`/workspaces/${ws}/reports`, { ...(signal && { signal }) }),
  report: (ws: string, id: string, signal?: AbortSignal) =>
    apiRequest<ReportDetailOut>(`/workspaces/${ws}/reports/${id}`, { ...(signal && { signal }) }),
  startReport: (ws: string) =>
    apiRequest<JobRef>(`/workspaces/${ws}/reports`, { method: "POST", timeoutMs: 30_000 }),
  approveReport: (
    ws: string,
    id: string,
    body: { version: number; acknowledged_claim_ids: string[] },
  ) =>
    apiRequest<ReportDetailOut>(`/workspaces/${ws}/reports/${id}/approve`, {
      method: "POST",
      body,
    }),
  sendBackReport: (ws: string, id: string, body: { version: number; reason: string }) =>
    apiRequest<ReportDetailOut>(`/workspaces/${ws}/reports/${id}/send-back`, {
      method: "POST",
      body,
    }),
  /** A plain link: the browser downloads the Markdown with the session cookie. */
  reportExportUrl: (ws: string, id: string) => apiUrl(`/workspaces/${ws}/reports/${id}/export`),

  // ---- review queue (IMP-59)
  flagged: (ws: string, signal?: AbortSignal) =>
    apiRequest<FlaggedOut>(`/workspaces/${ws}/review/flagged?limit=100`, {
      ...(signal && { signal }),
    }),
  reviewQueue: (ws: string, filters: ReviewFilters, offset: number, signal?: AbortSignal) =>
    apiRequest<ReviewQueueOut>(`/workspaces/${ws}/review?${reviewQuery(filters, offset)}`, {
      ...(signal && { signal }),
    }),
  reviewItem: (ws: string, recordId: string, signal?: AbortSignal) =>
    apiRequest<ReviewDetailOut>(`/workspaces/${ws}/review/${recordId}`, {
      ...(signal && { signal }),
    }),
  saveLabel: (ws: string, recordId: string, body: LabelIn) =>
    apiRequest<ReviewDetailOut>(`/workspaces/${ws}/review/${recordId}`, { method: "PUT", body }),
  /** A plain link: the browser downloads the JSON Lines with the session cookie. */
  reviewExportUrl: (ws: string) => apiUrl(`/workspaces/${ws}/review/export`),

  // ---- feedback records (API-27)
  recordDetail: (ws: string, id: string, signal?: AbortSignal) =>
    apiRequest<RecordDetailOut>(`/workspaces/${ws}/feedback/${id}`, {
      ...(signal && { signal }),
    }),

  // ---- observability (IMP-85), Owners only
  observability: (ws: string, window: ObservabilityWindow, signal?: AbortSignal) =>
    apiRequest<ObservabilityOut>(`/workspaces/${ws}/observability?window=${window}`, {
      ...(signal && { signal }),
    }),
  observabilityLogs: (
    ws: string,
    filter: { level: "info" | "warning"; requestId: string },
    signal?: AbortSignal,
  ) => {
    const query = new URLSearchParams({ level: filter.level, limit: "200" });
    if (filter.requestId) query.set("request_id", filter.requestId);
    return apiRequest<LogsOut>(`/workspaces/${ws}/observability/logs?${query.toString()}`, {
      ...(signal && { signal }),
    });
  },
  lineage: (ws: string, recordId: string, signal?: AbortSignal) =>
    apiRequest<LineageOut>(`/workspaces/${ws}/observability/lineage/${recordId}`, {
      ...(signal && { signal }),
    }),

  // ---- assistant (API-74 to API-77, IMP-64)
  chatSessions: (ws: string, signal?: AbortSignal) =>
    apiRequest<{ items: ChatSessionOut[] }>(`/workspaces/${ws}/chat/sessions`, {
      ...(signal && { signal }),
    }),
  createChatSession: (ws: string) =>
    apiRequest<ChatSessionOut>(`/workspaces/${ws}/chat/sessions`, { method: "POST", body: {} }),
  chatMessages: (ws: string, session: string, signal?: AbortSignal) =>
    apiRequest<{ items: ChatMessageOut[] }>(`/workspaces/${ws}/chat/sessions/${session}/messages`, {
      ...(signal && { signal }),
    }),
  ask: (
    ws: string,
    session: string,
    content: string,
    onEvent: (event: StreamEvent) => void,
    signal?: AbortSignal,
  ) =>
    apiEventStream(
      `/workspaces/${ws}/chat/sessions/${session}/messages`,
      { content },
      onEvent,
      signal,
    ),
  chatFeedback: (ws: string, message: string, feedback: "helpful" | "incorrect") =>
    apiRequest<null>(`/workspaces/${ws}/chat/messages/${message}/feedback`, {
      method: "POST",
      body: { feedback },
    }),
};

/** Period, source and pain-point filters as query parameters (IMP-35). */
export const REVIEW_PAGE = 50;

export function reviewQuery(filters: ReviewFilters, offset: number): string {
  const params = new URLSearchParams({
    status: filters.status,
    limit: String(REVIEW_PAGE),
    offset: String(offset),
  });
  if (filters.category) params.set("category", filters.category);
  if (filters.method) params.set("method", filters.method);
  if (filters.disagreement) params.set("disagreement", filters.disagreement);
  return params.toString();
}

/** The query string that limits a list to one import (IMP-83), or nothing. */
function scoped(importId: string | undefined): string {
  return importId ? `?import_id=${encodeURIComponent(importId)}` : "";
}

export function insightsQuery(filters: InsightsFilters): string {
  const query = new URLSearchParams();
  if (filters.from) query.set("from", filters.from);
  if (filters.to) query.set("to", filters.to);
  if (filters.source_type) query.set("source_type", filters.source_type);
  if (filters.import_id) query.set("import_id", filters.import_id);
  if (filters.pain_points_only) query.set("pain_points_only", "true");
  return query.toString();
}
