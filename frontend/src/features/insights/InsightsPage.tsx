import { Link } from "react-router";

import { EmptyState } from "@/components/layout/EmptyState";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { isActive, useAnalysisStatus } from "@/features/analysis/queries";
import { InsightsView } from "@/features/insights/InsightsView";
import { useInsights } from "@/features/insights/queries";
import { useActiveWorkspace } from "@/features/workspaces/active";

/**
 * The Insights page (IMP-36, own route: IMP-45). It shows the current analysis of the active
 * workspace; runs are started from the dashboard.
 */
export function InsightsPage() {
  const { active } = useActiveWorkspace();
  const analysis = useAnalysisStatus(active?.workspace_id);
  // Start the unfiltered insights now, beside the status check, rather than after it: the
  // view below reads the same cached query. With no analysis the API answers empty.
  useInsights(active?.workspace_id, {});

  if (!active) {
    return (
      <div className="rounded-xl border bg-card">
        <EmptyState
          title="No workspace yet"
          description="Insights belong to a workspace. Create one, import feedback and run the analysis."
          action={
            <Button asChild>
              <Link to="/workspaces">Create a workspace</Link>
            </Button>
          }
        />
      </div>
    );
  }
  if (analysis.isPending) {
    return <Skeleton className="h-64 w-full rounded-xl" aria-label="Loading analysis status" />;
  }
  if (analysis.isError) {
    return (
      <ErrorAlert
        error={analysis.error}
        title="Analysis status could not load"
        onRetry={() => void analysis.refetch()}
      />
    );
  }
  if (!analysis.data.current_run) {
    const running = isActive(analysis.data.latest_run);
    return (
      <div className="rounded-xl border bg-card">
        <EmptyState
          title={running ? "The first analysis is running" : "No analysis yet"}
          description={
            running
              ? "Themes, pain points and requests appear here as soon as it finishes."
              : analysis.data.analysable_records > 0
                ? `${analysis.data.analysable_records.toLocaleString()} records are ready. Run the analysis from the dashboard to see what customers raise most.`
                : "Import feedback, then run the analysis to see what customers raise most."
          }
          action={
            <Button asChild>
              {analysis.data.analysable_records > 0 ? (
                <Link to="/">Go to the dashboard</Link>
              ) : (
                <Link to="/imports">Import feedback</Link>
              )}
            </Button>
          }
        />
      </div>
    );
  }
  return <InsightsView ws={active.workspace_id} rerunning={isActive(analysis.data.latest_run)} />;
}
