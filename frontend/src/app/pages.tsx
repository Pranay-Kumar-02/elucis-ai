import { lazy } from "react";

/*
 * Every routed page, loaded on demand: one chunk per page keeps the first download small.
 * The shell is in the main chunk and shows a page skeleton while a page's code arrives.
 */
export const RegisterPage = lazy(() =>
  import("@/features/auth/RegisterPage").then((m) => ({ default: m.RegisterPage })),
);
export const SignInPage = lazy(() =>
  import("@/features/auth/SignInPage").then((m) => ({ default: m.SignInPage })),
);
export const AssistantPage = lazy(() =>
  import("@/features/assistant/AssistantPage").then((m) => ({ default: m.AssistantPage })),
);
export const DashboardPage = lazy(() =>
  import("@/features/dashboard/DashboardPage").then((m) => ({ default: m.DashboardPage })),
);
export const ImportDetailPage = lazy(() =>
  import("@/features/imports/ImportDetailPage").then((m) => ({ default: m.ImportDetailPage })),
);
export const InsightsPage = lazy(() =>
  import("@/features/insights/InsightsPage").then((m) => ({ default: m.InsightsPage })),
);
export const PrdsPage = lazy(() =>
  import("@/features/documents/PrdsPage").then((m) => ({ default: m.PrdsPage })),
);
export const PrdPage = lazy(() =>
  import("@/features/documents/PrdPage").then((m) => ({ default: m.PrdPage })),
);
export const PrioritiesPage = lazy(() =>
  import("@/features/priorities/PrioritiesPage").then((m) => ({ default: m.PrioritiesPage })),
);
export const MetricsPage = lazy(() =>
  import("@/features/metrics/MetricsPage").then((m) => ({ default: m.MetricsPage })),
);
export const ThemesPage = lazy(() =>
  import("@/features/themes/ThemesPage").then((m) => ({ default: m.ThemesPage })),
);
export const RequestsPage = lazy(() =>
  import("@/features/requests/RequestsPage").then((m) => ({ default: m.RequestsPage })),
);
export const ReportsPage = lazy(() =>
  import("@/features/reports/ReportsPage").then((m) => ({ default: m.ReportsPage })),
);
export const ReportPage = lazy(() =>
  import("@/features/reports/ReportPage").then((m) => ({ default: m.ReportPage })),
);
export const ReviewPage = lazy(() =>
  import("@/features/review/ReviewPage").then((m) => ({ default: m.ReviewPage })),
);
export const RoadmapPage = lazy(() =>
  import("@/features/roadmap/RoadmapPage").then((m) => ({ default: m.RoadmapPage })),
);
export const ImportsPage = lazy(() =>
  import("@/features/sources/ImportsPage").then((m) => ({ default: m.ImportsPage })),
);
export const SystemStatusPage = lazy(() =>
  import("@/features/system/SystemStatusPage").then((m) => ({ default: m.SystemStatusPage })),
);
export const ObservabilityPage = lazy(() =>
  import("@/features/observability/ObservabilityPage").then((m) => ({
    default: m.ObservabilityPage,
  })),
);
export const MembersPage = lazy(() =>
  import("@/features/workspaces/MembersPage").then((m) => ({ default: m.MembersPage })),
);
export const WorkspaceSettingsPage = lazy(() =>
  import("@/features/workspaces/WorkspaceSettingsPage").then((m) => ({
    default: m.WorkspaceSettingsPage,
  })),
);
export const InvitePage = lazy(() =>
  import("@/features/workspaces/InvitePage").then((m) => ({ default: m.InvitePage })),
);
export const WorkspacesPage = lazy(() =>
  import("@/features/workspaces/WorkspacesPage").then((m) => ({ default: m.WorkspacesPage })),
);
export const SearchPage = lazy(() =>
  import("@/features/search/SearchPage").then((m) => ({ default: m.SearchPage })),
);
