import { Suspense, type ReactNode } from "react";
import { Navigate, type RouteObject } from "react-router";

import {
  AssistantPage,
  DashboardPage,
  ImportDetailPage,
  ImportsPage,
  InsightsPage,
  InvitePage,
  PrdPage,
  PrdsPage,
  PrioritiesPage,
  ReportPage,
  ReportsPage,
  RequestsPage,
  SearchPage,
  ReviewPage,
  RoadmapPage,
  ThemesPage,
  MetricsPage,
  MembersPage,
  ObservabilityPage,
  RegisterPage,
  SignInPage,
  SystemStatusPage,
  WorkspaceSettingsPage,
  WorkspacesPage,
} from "@/app/pages";
import { AppShell, type RouteHandle } from "@/components/layout/AppShell";
import { NotFoundPage } from "@/components/layout/NotFoundPage";
import { AuthSkeleton } from "@/components/layout/PageSkeleton";
import { RouteError } from "@/components/layout/RouteError";
import { RequireAuth } from "@/features/auth/RequireAuth";

/** Public pages load outside the shell, so they bring their own skeleton. */
const publicPage = (page: ReactNode) => <Suspense fallback={<AuthSkeleton />}>{page}</Suspense>;

const handle = (title: string): RouteHandle => ({ title });

/** Route table. Sections from D12 are added here as each one is built end to end. */
export const routes: RouteObject[] = [
  // Public: everything else needs a session (FR-AUTH-02).
  { path: "/sign-in", element: publicPage(<SignInPage />), errorElement: <RouteError /> },
  { path: "/register", element: publicPage(<RegisterPage />), errorElement: <RouteError /> },
  {
    path: "/",
    element: (
      <RequireAuth>
        <AppShell />
      </RequireAuth>
    ),
    errorElement: <RouteError />,
    children: [
      { index: true, element: <DashboardPage />, handle: handle("Dashboard") },
      { path: "insights", element: <InsightsPage />, handle: handle("Insights") },
      { path: "themes", element: <ThemesPage />, handle: handle("Themes") },
      { path: "requests", element: <RequestsPage />, handle: handle("Requests") },
      { path: "search", element: <SearchPage />, handle: handle("Search") },
      { path: "review", element: <ReviewPage />, handle: handle("Review") },
      { path: "metrics", element: <MetricsPage />, handle: handle("Metrics") },
      { path: "priorities", element: <PrioritiesPage />, handle: handle("Priorities") },
      { path: "prds", element: <PrdsPage />, handle: handle("PRDs") },
      { path: "prds/:docId", element: <PrdPage />, handle: handle("PRD") },
      { path: "roadmap", element: <RoadmapPage />, handle: handle("Roadmap") },
      { path: "reports", element: <ReportsPage />, handle: handle("Reports") },
      { path: "reports/:reportId", element: <ReportPage />, handle: handle("Report") },
      { path: "assistant", element: <AssistantPage />, handle: handle("Assistant") },
      { path: "imports", element: <ImportsPage />, handle: handle("Imports") },
      { path: "imports/:importId", element: <ImportDetailPage />, handle: handle("Import") },
      { path: "workspaces", element: <WorkspacesPage />, handle: handle("Workspaces") },
      { path: "invite", element: <InvitePage />, handle: handle("Invitation") },
      { path: "settings/general", element: <WorkspaceSettingsPage />, handle: handle("Settings") },
      { path: "settings/members", element: <MembersPage />, handle: handle("Members") },
      { path: "settings/system", element: <SystemStatusPage />, handle: handle("System status") },
      {
        path: "settings/observability",
        element: <ObservabilityPage />,
        handle: handle("Observability"),
      },
      { path: "settings", element: <Navigate to="/settings/general" replace /> },
      // Earlier development paths.
      { path: "system", element: <Navigate to="/settings/system" replace /> },
      { path: "dev/file-preview", element: <Navigate to="/imports" replace /> },
      { path: "*", element: <NotFoundPage />, handle: handle("Not found") },
    ],
  },
];
