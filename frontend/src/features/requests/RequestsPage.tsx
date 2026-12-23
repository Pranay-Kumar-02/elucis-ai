import { Search } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import { EmptyState } from "@/components/layout/EmptyState";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { DecisionLinks, LinkedRecords } from "@/features/insights/GroupDetail";
import { OpenRecordContext } from "@/features/insights/openRecord";
import { ImportScopeNote, ImportScopeSelect } from "@/features/insights/ImportScope";
import { useImportParam } from "@/features/insights/importParam";
import { useRequestDetail, useRequests } from "@/features/insights/queries";
import { RecordDrawer } from "@/features/insights/RecordDrawer";
import { RequestTable } from "@/features/insights/RequestTable";
import { usePriorities } from "@/features/priorities/queries";
import { sourceTypes } from "@/features/sources/fields";
import { useActiveWorkspace } from "@/features/workspaces/active";
import type { RequestOut } from "@/lib/api/types";

const NO_FILTERS = {};

type Sort = "records" | "sources" | "priority";

const sortLabels: Record<Sort, string> = {
  records: "asks",
  sources: "sources",
  priority: "priority",
};

const sourceLabel = (value: string) => sourceTypes.find((s) => s.value === value)?.label ?? value;

function sortRequests(
  requests: RequestOut[],
  sort: Sort,
  ranks: Map<string, number>,
): RequestOut[] {
  const byRecords = (a: RequestOut, b: RequestOut) =>
    b.record_count - a.record_count || a.title.localeCompare(b.title);
  return [...requests].sort((a, b) => {
    if (sort === "sources") {
      return Object.keys(b.sources).length - Object.keys(a.sources).length || byRecords(a, b);
    }
    if (sort === "priority") {
      const ra = ranks.get(a.id) ?? Number.POSITIVE_INFINITY;
      const rb = ranks.get(b.id) ?? Number.POSITIVE_INFINITY;
      return ra === rb ? byRecords(a, b) : ra - rb;
    }
    return byRecords(a, b);
  });
}

function matches(request: RequestOut, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return [request.title, ...request.asks.map((a) => a.ask)].some((t) =>
    t.toLowerCase().includes(q),
  );
}

/** An opened group: every ask, where it stands, and its records. */
function RequestExtras({ ws, request }: { ws: string; request: RequestOut }) {
  const detail = useRequestDetail(ws, request.id, NO_FILTERS, true);
  return (
    <div className="space-y-3 pt-1">
      <section className="space-y-2 rounded-xl border p-4">
        <h3 className="text-small font-semibold text-ink">
          Asks in this group ({request.asks.length.toLocaleString()})
        </h3>
        <ul aria-label="Asks in this group" className="space-y-1 text-small text-ink-2">
          {request.asks.map((a) => (
            <li key={a.ask} className="flex justify-between gap-4">
              <span>“{a.ask}”</span>
              <span className="text-ink-3 tabular-nums">{a.n.toLocaleString()}</span>
            </li>
          ))}
        </ul>
      </section>
      {detail.isError ? (
        <ErrorAlert
          error={detail.error}
          title="Its priority and PRDs could not load"
          onRetry={() => void detail.refetch()}
        />
      ) : (
        <DecisionLinks
          kind="request"
          id={request.id}
          links={detail.data?.links}
          loading={detail.isPending}
        />
      )}
      <LinkedRecords ws={ws} group={{ request_id: request.id }} total={request.record_count} />
    </div>
  );
}

function RequestsView({
  ws,
  requests,
  ranks,
}: {
  ws: string;
  requests: RequestOut[];
  ranks: Map<string, number>;
}) {
  const [params] = useSearchParams();
  const linked = params.get("group") ?? undefined; // ?group=<id> opens that group (Assistant links)
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<Sort>("records");
  const [openRecord, setOpenRecord] = useState<string | null>(null);
  const shown = sortRequests(
    requests.filter((r) => matches(r, query)),
    sort,
    ranks,
  );
  const identities = requests.some((r) => r.known_customers > 0);
  return (
    <OpenRecordContext.Provider value={setOpenRecord}>
      <RecordDrawer
        ws={ws}
        recordId={openRecord}
        onClose={() => {
          setOpenRecord(null);
        }}
      />
      <div className="mb-6 flex flex-wrap items-end gap-3 rounded-xl border bg-card p-4">
        <div className="w-full max-w-sm">
          <Label htmlFor="requests-search">Search requests</Label>
          <div className="relative">
            <Search
              className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-3"
              aria-hidden
            />
            <Input
              id="requests-search"
              type="search"
              className="pl-9"
              placeholder="Title or ask"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
              }}
            />
          </div>
        </div>
        <div className="w-56">
          <Label htmlFor="requests-sort">Sort by</Label>
          <NativeSelect
            id="requests-sort"
            value={sort}
            onChange={(e) => {
              setSort(e.target.value as Sort);
            }}
          >
            <option value="records">Asks</option>
            <option value="sources">Sources</option>
            <option value="priority">Priority</option>
          </NativeSelect>
        </div>
        <p className="text-small text-ink-3 sm:ml-auto">
          {shown.length.toLocaleString()} of {requests.length.toLocaleString()} groups
        </p>
      </div>
      <RequestTable
        requests={shown}
        identities={identities}
        ws={ws}
        filters={NO_FILTERS}
        heading="Request groups"
        rankedBy={sortLabels[sort]}
        showAll
        openId={linked}
        empty="No request groups match. Try another word, or clear the search."
        meta={(r) =>
          [
            Object.entries(r.sources)
              .map(([source, n]) => `${sourceLabel(source)} ${n.toLocaleString()}`)
              .join(", "),
            ranks.has(r.id) ? `Priority rank ${String(ranks.get(r.id))}` : "Not ranked",
          ].join(" · ")
        }
        extra={(r) => <RequestExtras ws={ws} request={r} />}
      />
    </OpenRecordContext.Provider>
  );
}

/**
 * Requests (IMP-62): every feature-request group of the current analysis, searchable and
 * sortable, each with its asks, quotes, records and where it stands on Priorities, PRDs and
 * the roadmap.
 */
export function RequestsPage() {
  const { active } = useActiveWorkspace();
  const ws = active?.workspace_id;
  const [importId, setImportId] = useImportParam();
  const requests = useRequests(ws, importId);
  const priorities = usePriorities(ws, importId);
  const scope = ws && (
    <div className="mb-4 flex flex-wrap items-center gap-3">
      <ImportScopeSelect ws={ws} value={importId} onChange={setImportId} />
      {importId && (
        <ImportScopeNote
          ws={ws}
          importId={importId}
          what="Counting"
          onClear={() => {
            setImportId(undefined);
          }}
        />
      )}
    </div>
  );

  const header = (
    <PageHeader
      title="Requests"
      description="What customers ask for, grouped by meaning from the latest analysis. Open a group for every way it was asked, its quotes and records, and its priority, PRD and roadmap place."
    />
  );

  if (!active || !ws) {
    return (
      <>
        {header}
        <div className="rounded-xl border bg-card">
          <EmptyState
            title="No workspace yet"
            description="Requests belong to a workspace. Create one, import feedback and run the analysis."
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
  if (requests.isPending || priorities.isPending) {
    return (
      <>
        {header}
        <Skeleton className="h-96 w-full rounded-xl" aria-label="Loading requests" />
      </>
    );
  }
  if (requests.isError || priorities.isError) {
    const failed = requests.isError ? requests : priorities;
    return (
      <>
        {header}
        <ErrorAlert
          error={failed.error}
          title="Requests could not load"
          onRetry={() => void failed.refetch()}
        />
      </>
    );
  }
  if (!priorities.data.run_id) {
    return (
      <>
        {header}
        <div className="rounded-xl border bg-card">
          <EmptyState
            title="No analysis yet"
            description="Request groups come from the analysis. Import feedback and run it from the dashboard."
            action={
              <Button asChild>
                <Link to="/">Go to the dashboard</Link>
              </Button>
            }
          />
        </div>
      </>
    );
  }
  if (requests.data.items.length === 0) {
    return (
      <>
        {header}
        {scope}
        <div className="rounded-xl border bg-card">
          <EmptyState
            title={
              importId
                ? "No feature requests in this import"
                : "No feature requests in this analysis"
            }
            description={
              importId
                ? "No record of this import in the current analysis asks for something new or changed."
                : "No record in the current analysis asks for something new or changed."
            }
          />
        </div>
      </>
    );
  }
  const ranks = new Map(
    priorities.data.items.filter((i) => i.kind === "request").map((i) => [i.id, i.rank]),
  );
  return (
    <>
      {header}
      {scope}
      <RequestsView ws={ws} requests={requests.data.items} ranks={ranks} />
    </>
  );
}
