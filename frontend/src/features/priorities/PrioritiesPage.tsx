import { ArrowDown, ArrowUp } from "lucide-react";
import { useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";

import { EmptyState } from "@/components/layout/EmptyState";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDay } from "@/features/imports/labels";
import { OpenRecordContext } from "@/features/insights/openRecord";
import { RecordDrawer } from "@/features/insights/RecordDrawer";
import { KindBadge, PriorityDossier } from "@/features/priorities/PriorityDossier";
import { usePriorities } from "@/features/priorities/queries";
import { ImportScopeNote, ImportScopeSelect } from "@/features/insights/ImportScope";
import { useImportParam } from "@/features/insights/importParam";
import { ScoringPanel } from "@/features/priorities/ScoringPanel";
import { useActiveWorkspace } from "@/features/workspaces/active";
import type { PrioritiesOut, PriorityOut } from "@/lib/api/types";
import { cn, scrollBehavior } from "@/lib/utils";

/** Items shown before "Show all": the head of the ranking, where decisions are made. */
const TOP = 15;

function Moved({ delta }: { delta: number | undefined }) {
  if (!delta) return null;
  const up = delta > 0;
  const Icon = up ? ArrowUp : ArrowDown;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-0.5 text-caption font-medium tabular-nums",
        up ? "text-accent-text" : "text-ink-3",
      )}
    >
      <Icon className="size-3" aria-hidden />
      <span className="sr-only">{up ? "Moved up" : "Moved down"} </span>
      {Math.abs(delta)}
    </span>
  );
}

function Row({
  item,
  selected,
  delta,
  onSelect,
}: {
  item: PriorityOut;
  selected: boolean;
  delta: number | undefined;
  onSelect: () => void;
}) {
  return (
    <li>
      <button
        type="button"
        aria-current={selected ? "true" : undefined}
        onClick={onSelect}
        className={cn(
          "grid w-full grid-cols-[2rem_minmax(0,1fr)_auto] items-start gap-x-3 rounded-lg px-3 py-3 text-left transition-colors duration-150",
          selected ? "bg-hover shadow-[inset_2px_0_0_var(--accent)]" : "hover:bg-background",
        )}
      >
        <span
          className={cn(
            "text-heading font-semibold tabular-nums",
            selected ? "text-accent-text" : "text-ink-3",
          )}
        >
          {item.rank}
        </span>
        <span className="min-w-0">
          <span className="block text-body font-semibold text-ink">{item.title}</span>
          <span className="mt-1 flex flex-wrap items-center gap-2 text-small text-ink-2">
            <KindBadge item={item} />
            {item.record_count.toLocaleString()} {item.record_count === 1 ? "record" : "records"}
            {item.carried_over && (
              <span className="rounded-full bg-background px-2 py-0.5 text-caption text-ink-3">
                Carried over from previous run
              </span>
            )}
          </span>
        </span>
        <span className="text-right">
          <span className="block text-heading font-semibold text-ink tabular-nums">
            {item.score.toLocaleString()}
          </span>
          <Moved delta={delta} />
        </span>
      </button>
    </li>
  );
}

function PrioritiesView({
  ws,
  data,
  canEdit,
  canChangeScoring,
}: {
  ws: string;
  data: PrioritiesOut;
  canEdit: boolean;
  canChangeScoring: boolean;
}) {
  const [params] = useSearchParams();
  // ?item=<id> opens that item's dossier (links from the roadmap).
  const [selectedId, setSelectedId] = useState<string | null>(() => params.get("item"));
  const [all, setAll] = useState(false);
  const [openRecord, setOpenRecord] = useState<string | null>(null);
  const [moves, setMoves] = useState<Record<string, number>>({});
  const dossierRef = useRef<HTMLDivElement>(null);
  const items = data.items;
  const selected = items.find((i) => i.id === selectedId) ?? items[0];
  const shown = all ? items : items.slice(0, TOP);
  if (selected && !shown.includes(selected)) shown.push(selected);

  return (
    <OpenRecordContext.Provider value={setOpenRecord}>
      <RecordDrawer
        ws={ws}
        recordId={openRecord}
        onClose={() => {
          setOpenRecord(null);
        }}
      />
      <ScoringPanel
        ws={ws}
        scoring={data.scoring}
        canChange={canChangeScoring}
        onMoved={setMoves}
      />
      <div className="mt-6 grid items-start gap-6 lg:grid-cols-[minmax(0,24rem)_minmax(0,1fr)]">
        <section aria-labelledby="ranking-heading" className="rounded-xl border bg-card p-2">
          <div className="flex items-baseline justify-between gap-2 px-3 pt-2 pb-1">
            <h2 id="ranking-heading" className="text-body font-semibold">
              Ranking
            </h2>
            <span className="text-small text-ink-3">Score</span>
          </div>
          <ol className="space-y-0.5">
            {shown.map((item) => (
              <Row
                key={item.id}
                item={item}
                selected={item.id === selected?.id}
                delta={moves[item.id]}
                onSelect={() => {
                  setSelectedId(item.id);
                  // Below the lg breakpoint the dossier sits under the list: bring it into view.
                  if (window.matchMedia("(max-width: 1023px)").matches) {
                    dossierRef.current?.scrollIntoView({
                      behavior: scrollBehavior(),
                      block: "start",
                    });
                  }
                }}
              />
            ))}
          </ol>
          {items.length > TOP && (
            <div className="px-3 py-2">
              <Button
                variant="ghost"
                size="sm"
                className="-ml-2 text-ink-2"
                onClick={() => {
                  setAll((v) => !v);
                }}
              >
                {all ? `Show the top ${String(TOP)}` : `Show all ${items.length.toLocaleString()}`}
              </Button>
            </div>
          )}
        </section>
        {selected && (
          <div
            ref={dossierRef}
            className="min-w-0 scroll-mt-20 rounded-xl border bg-card p-5 sm:p-6"
          >
            <PriorityDossier
              key={selected.id}
              ws={ws}
              item={selected}
              formula={data.scoring.formula}
              canEdit={canEdit}
              onMoved={setMoves}
              importId={data.import_id ?? undefined}
            />
          </div>
        )}
      </div>
    </OpenRecordContext.Provider>
  );
}

/**
 * Priorities (D12 opportunities, named as the owner asked; IMP-50): pain points and request
 * groups ranked by the workspace's framework (RICE by default, IMP-72), each with its full breakdown, a person's effort and its evidence.
 */
export function PrioritiesPage() {
  const { active } = useActiveWorkspace();
  const [importId, setImportId] = useImportParam();
  const priorities = usePriorities(active?.workspace_id, importId);

  const header = (
    <PageHeader
      title="Priorities"
      description="Pain points and feature requests ranked by the workspace's scoring framework. Every input shows where it comes from and why."
      meta={
        priorities.data?.run_finished_at &&
        `From the analysis finished ${formatDay(priorities.data.run_finished_at)}`
      }
    />
  );

  if (!active) {
    return (
      <>
        {header}
        <div className="rounded-xl border bg-card">
          <EmptyState
            title="No workspace yet"
            description="Priorities belong to a workspace. Create one, import feedback and run the analysis."
            action={
              <Button asChild>
                <Link to="/workspaces">Create a workspace</Link>
              </Button>
            }
          />
        </div>
      </>
    );
  }
  if (priorities.isPending) {
    return (
      <>
        {header}
        <Skeleton className="h-96 w-full rounded-xl" aria-label="Loading priorities" />
      </>
    );
  }
  if (priorities.isError) {
    return (
      <>
        {header}
        <ErrorAlert
          error={priorities.error}
          title="Priorities could not load"
          onRetry={() => void priorities.refetch()}
        />
      </>
    );
  }
  const data = priorities.data;
  return (
    <>
      {header}
      {data.run_id && (
        <div className="mb-6 flex flex-wrap items-center gap-3">
          <ImportScopeSelect ws={active.workspace_id} value={importId} onChange={setImportId} />
          {importId && (
            <ImportScopeNote
              ws={active.workspace_id}
              importId={importId}
              what="Ranked on"
              onClear={() => {
                setImportId(undefined);
              }}
            />
          )}
        </div>
      )}
      {!data.run_id ? (
        <div className="rounded-xl border bg-card">
          <EmptyState
            title="No analysis yet"
            description="Priorities are scored from the analysis. Import feedback and run it from the dashboard."
            action={
              <Button asChild>
                <Link to="/">Go to the dashboard</Link>
              </Button>
            }
          />
        </div>
      ) : data.items.length === 0 ? (
        <div className="rounded-xl border bg-card">
          <EmptyState
            title={importId ? "Nothing to prioritise in this import" : "Nothing to prioritise yet"}
            description={
              importId
                ? "This import's records in the current analysis form no pain point or feature request."
                : "The current analysis found no pain points or feature requests."
            }
          />
        </div>
      ) : (
        <PrioritiesView
          ws={active.workspace_id}
          data={data}
          canEdit={active.role !== "viewer"}
          canChangeScoring={active.role === "owner"}
        />
      )}
    </>
  );
}
