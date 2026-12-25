import { Link } from "react-router";

import { PainBadge } from "@/components/evidence/Chips";
import { EmptyState } from "@/components/layout/EmptyState";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useDocuments } from "@/features/documents/queries";
import { formatWhen } from "@/features/imports/labels";
import { useActiveWorkspace } from "@/features/workspaces/active";
import type { DecisionOut, DocStatus, DocumentOut } from "@/lib/api/types";
import { cn } from "@/lib/utils";

const docStatusLabel: Record<DocStatus, string> = {
  generating: "Writing…",
  draft: "Draft",
  approved: "Approved",
  generation_failed: "Not written",
};

export function StatusChip({
  status,
  decision,
}: {
  status: DocStatus;
  decision?: DecisionOut | null;
}) {
  const sentBack = decision?.decision === "sent_back";
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full px-2.5 py-0.5 text-caption font-medium whitespace-nowrap",
        status === "generation_failed"
          ? "bg-ember-soft text-ember"
          : status === "generating"
            ? "bg-mist text-ink-2"
            : status === "approved"
              ? "bg-success/15 text-success"
              : sentBack
                ? "bg-warning/15 text-warning"
                : "bg-lagoon-tint text-lagoon",
      )}
    >
      {sentBack ? "Sent back" : docStatusLabel[status]}
    </span>
  );
}

function Row({ doc }: { doc: DocumentOut }) {
  return (
    <li>
      <Link
        to={`/prds/${doc.id}`}
        className="grid gap-x-4 gap-y-1 px-5 py-4 transition-colors hover:bg-mist sm:grid-cols-[minmax(0,1fr)_auto]"
      >
        <span className="min-w-0">
          <span className="block text-body font-semibold text-ink">{doc.title}</span>
          <span className="mt-1 flex flex-wrap items-center gap-2 text-small text-ink-3">
            {doc.source_kind === "theme" ? (
              <PainBadge />
            ) : (
              <span className="rounded-full bg-lagoon-tint px-2.5 py-0.5 text-caption font-medium text-lagoon">
                Feature request
              </span>
            )}
            From “{doc.source_title}”
            {!doc.source_in_current_run && (
              <span
                className="rounded-full bg-mist px-2 py-0.5 text-caption text-ink-3"
                title="The pain point or request group this PRD was written from is not in the latest analysis. The PRD and its evidence are unchanged."
              >
                Not in the latest analysis
              </span>
            )}
          </span>
        </span>
        <span className="flex flex-wrap items-center gap-3 text-small text-ink-3 sm:justify-end">
          <StatusChip status={doc.status} decision={doc.last_decision} />
          {doc.last_decision && <span>by {doc.last_decision.by}</span>}
          {(doc.status === "draft" || doc.status === "approved") && (
            <span className={cn(doc.issues > 0 && "font-medium text-ember")}>
              {doc.issues === 0
                ? "Citations checked"
                : `${String(doc.issues)} citation flag${doc.issues === 1 ? "" : "s"}`}
            </span>
          )}
          {doc.current_version > 0 && <span>Version {doc.current_version}</span>}
          <span>{formatWhen(doc.last_decision?.at ?? doc.updated_at ?? doc.created_at)}</span>
        </span>
      </Link>
    </li>
  );
}

/** PRDs (D12 Documents, named as the owner asked; IMP-51): every draft, newest first. */
export function PrdsPage() {
  const { active } = useActiveWorkspace();
  const docs = useDocuments(active?.workspace_id);
  return (
    <>
      <PageHeader
        title="PRDs"
        description="Product requirement drafts written by the local model from masked customer feedback. Every problem and evidence statement cites the records behind it."
      />
      {!active ? (
        <div className="rounded-xl border bg-card">
          <EmptyState title="No workspace yet" description="PRDs belong to a workspace." />
        </div>
      ) : docs.isPending ? (
        <Skeleton className="h-48 w-full rounded-xl" aria-label="Loading PRDs" />
      ) : docs.isError ? (
        <ErrorAlert
          error={docs.error}
          title="PRDs could not load"
          onRetry={() => void docs.refetch()}
        />
      ) : docs.data.items.length === 0 ? (
        <div className="rounded-xl border bg-card">
          <EmptyState
            title="No PRDs yet"
            description="Open Priorities or Insights and choose Generate PRD on a pain point or feature request."
            action={
              <Button asChild>
                <Link to="/priorities">Open Priorities</Link>
              </Button>
            }
          />
        </div>
      ) : (
        <ul className="divide-y overflow-hidden rounded-xl border bg-card">
          {docs.data.items.map((d) => (
            <Row key={d.id} doc={d} />
          ))}
        </ul>
      )}
    </>
  );
}
