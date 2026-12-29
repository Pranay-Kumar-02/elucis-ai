import { ArrowRight } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";

import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { categoryLabels } from "@/features/analysis/queries";
import { StatusChip } from "@/features/documents/PrdsPage";
import { formatDay } from "@/features/imports/labels";
import { useOpenRecord } from "@/features/insights/openRecord";
import { useGroupRecords } from "@/features/insights/queries";
import { sourceTypes } from "@/features/sources/fields";
import type { ItemLinksOut, PriorityKind, RoadmapLane } from "@/lib/api/types";

const laneLabels: Record<RoadmapLane, string> = {
  now: "Now",
  next: "Next",
  later: "Later",
  unscheduled: "Unscheduled",
};

const sourceLabel = (value: string) =>
  sourceTypes.find((s) => s.value === value)?.label ?? value.replace("_", " ");

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-2 rounded-xl border p-4">
      <h3 className="text-small font-semibold text-ink">{title}</h3>
      {children}
    </section>
  );
}

/** Where a theme or request group stands in the decision flow: rank, PRDs, roadmap lane. */
export function DecisionLinks({
  kind,
  id,
  links,
  loading,
}: {
  kind: PriorityKind;
  id: string;
  links: ItemLinksOut | null | undefined;
  loading: boolean;
}) {
  return (
    <Section title="Priority, PRD and roadmap">
      {loading || !links ? (
        <Skeleton className="h-16 w-full" aria-label="Loading its priority" />
      ) : (
        <dl className="grid gap-x-6 gap-y-2 text-small sm:grid-cols-[8rem_minmax(0,1fr)]">
          <dt className="text-ink-3">Priority</dt>
          <dd>
            {links.priority ? (
              <Link className="text-accent-text hover:underline" to={`/priorities?item=${id}`}>
                Rank {links.priority.rank} of {links.priority.of}, score{" "}
                {links.priority.score.toLocaleString()}
              </Link>
            ) : kind === "theme" ? (
              "Not ranked: only pain points are scored on Priorities."
            ) : (
              "Not ranked in the current analysis."
            )}
          </dd>
          <dt className="text-ink-3">PRD</dt>
          <dd className="space-y-1">
            {links.prds.length === 0
              ? "No PRD yet."
              : links.prds.map((prd) => (
                  <p key={prd.id} className="flex flex-wrap items-center gap-2">
                    <Link className="text-accent-text hover:underline" to={`/prds/${prd.id}`}>
                      {prd.title}
                    </Link>
                    <StatusChip status={prd.status} />
                  </p>
                ))}
          </dd>
          <dt className="text-ink-3">Roadmap</dt>
          <dd>
            {links.roadmap ? (
              <Link className="text-accent-text hover:underline" to="/roadmap">
                {laneLabels[links.roadmap.lane]} on “{links.roadmap.name}”
              </Link>
            ) : (
              "Not on a roadmap."
            )}
          </dd>
        </dl>
      )}
    </Section>
  );
}

/** Every record of a theme or request group, newest first; each opens in the record drawer. */
export function LinkedRecords({
  ws,
  group,
  total,
}: {
  ws: string;
  group: { theme_id: string } | { request_id: string };
  total: number;
}) {
  const records = useGroupRecords(ws, group);
  const openRecord = useOpenRecord();
  const items = records.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <Section title={`Linked records (${total.toLocaleString()})`}>
      {records.isPending && <Skeleton className="h-24 w-full" aria-label="Loading records" />}
      {records.isError && (
        <ErrorAlert
          error={records.error}
          title="The records could not load"
          onRetry={() => void records.refetch()}
        />
      )}
      {records.data &&
        (items.length === 0 ? (
          <p className="text-small text-ink-3">No records with readable text.</p>
        ) : (
          <ul aria-label="Linked records" className="divide-y">
            {items.map((r) => (
              <li key={r.id}>
                <button
                  type="button"
                  className="w-full py-2.5 text-left hover:bg-background/60"
                  onClick={() => {
                    openRecord(r.id);
                  }}
                >
                  <p className="line-clamp-2 text-small text-ink">{r.text}</p>
                  <p className="mt-1 text-caption text-ink-3">
                    {[
                      sourceLabel(r.source_type),
                      r.occurred_at ? formatDay(r.occurred_at) : null,
                      r.category ? (categoryLabels[r.category] ?? r.category) : null,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                </button>
              </li>
            ))}
          </ul>
        ))}
      {records.hasNextPage && (
        <Button
          variant="ghost"
          size="sm"
          className="-ml-2 text-accent-text"
          disabled={records.isFetchingNextPage}
          onClick={() => void records.fetchNextPage()}
        >
          {records.isFetchingNextPage ? "Loading…" : "Show more records"}
          <ArrowRight aria-hidden />
        </Button>
      )}
    </Section>
  );
}
