import { ScrollText } from "lucide-react";
import { Link, useNavigate } from "react-router";

import { EmptyState } from "@/components/layout/EmptyState";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusChip } from "@/features/documents/PrdsPage";
import { formatWhen } from "@/features/imports/labels";
import { useReports, useStartReport } from "@/features/reports/queries";
import { useActiveWorkspace } from "@/features/workspaces/active";
import type { ReportOut } from "@/lib/api/types";
import { cn } from "@/lib/utils";

function Row({ report }: { report: ReportOut }) {
  return (
    <li>
      <Link
        to={`/reports/${report.id}`}
        className="grid gap-x-4 gap-y-1 px-5 py-4 transition-colors hover:bg-mist sm:grid-cols-[minmax(0,1fr)_auto]"
      >
        <span className="min-w-0 text-body font-semibold text-ink">{report.title}</span>
        <span className="flex flex-wrap items-center gap-3 text-small text-ink-3 sm:justify-end">
          <StatusChip status={report.status} decision={report.last_decision} />
          {(report.status === "draft" || report.status === "approved") && (
            <span className={cn(report.issues > 0 && "font-medium text-ember")}>
              {report.issues === 0
                ? "Citations checked"
                : `${String(report.issues)} citation flag${report.issues === 1 ? "" : "s"}`}
            </span>
          )}
          <span>{formatWhen(report.created_at)}</span>
        </span>
      </Link>
    </li>
  );
}

/** Reports (IMP-76): executive summaries of the workspace, newest first. */
export function ReportsPage() {
  const { active } = useActiveWorkspace();
  const ws = active?.workspace_id;
  const reports = useReports(ws);
  const start = useStartReport(ws ?? "");
  const navigate = useNavigate();
  const canWrite = active ? active.role !== "viewer" : false;
  const busy = reports.data?.items.some((r) => r.status === "generating") ?? false;
  return (
    <>
      <PageHeader
        title="Reports"
        description="Executive summaries and product strategy reports. Every figure comes from this workspace's data, and every statement cites the customer records behind it."
        actions={
          canWrite &&
          reports.isSuccess && (
            <Button
              disabled={busy || start.isPending}
              onClick={() => {
                start.mutate(undefined, {
                  onSuccess: (ref) => {
                    void navigate(`/reports/${ref.resource_id}`);
                  },
                });
              }}
            >
              <ScrollText aria-hidden />
              {busy
                ? "Writing a report…"
                : start.isPending
                  ? "Starting…"
                  : "Generate executive summary"}
            </Button>
          )
        }
      />
      {start.isError && <ErrorAlert error={start.error} title="The report could not start" />}
      {!active ? (
        <div className="rounded-xl border bg-card">
          <EmptyState title="No workspace yet" description="Reports belong to a workspace." />
        </div>
      ) : reports.isPending ? (
        <Skeleton className="h-48 w-full rounded-xl" aria-label="Loading reports" />
      ) : reports.isError ? (
        <ErrorAlert
          error={reports.error}
          title="Reports could not load"
          onRetry={() => void reports.refetch()}
        />
      ) : reports.data.items.length === 0 ? (
        <div className="rounded-xl border bg-card">
          <EmptyState
            title="No reports yet"
            description={
              canWrite
                ? "Generate an executive summary: top pain points and trends, feedback and usage, priorities, the roadmap and milestones, risks and open questions."
                : "An Owner or Editor can generate an executive summary for this workspace."
            }
          />
        </div>
      ) : (
        <ul className="divide-y overflow-hidden rounded-xl border bg-card">
          {reports.data.items.map((r) => (
            <Row key={r.id} report={r} />
          ))}
        </ul>
      )}
    </>
  );
}
