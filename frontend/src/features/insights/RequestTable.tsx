import { ChevronDown } from "lucide-react";
import { useState, type ReactNode } from "react";

import { ShareBar } from "@/components/evidence/Chips";
import { EmptyState } from "@/components/layout/EmptyState";
import { GeneratePrdButton } from "@/features/documents/GeneratePrdButton";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { percent } from "@/features/insights/format";
import { useRequestDetail } from "@/features/insights/queries";
import { reach } from "@/features/insights/rank";
import { EvidenceQuote, TrendLabel } from "@/features/insights/ThemeExplorer";
import type { InsightsFilters, RequestOut } from "@/lib/api/types";
import { cn } from "@/lib/utils";

/** Requests shown before "Show all": the head of the ranking, where decisions are made. */
const TOP_REQUESTS = 10;
/** Rows drawn at a time on the Requests page: hundreds at once block a phone (#110). */
const PAGE = 50;

const GRID = "grid grid-cols-[2.5rem_minmax(0,1fr)_6rem_10rem_6.5rem_8.5rem] items-start gap-x-4";

function RequestRow({
  request,
  rank,
  ws,
  filters,
  identities,
  maxShare,
  meta,
  extra,
  defaultOpen = false,
}: {
  request: RequestOut;
  rank: number;
  ws: string;
  filters: InsightsFilters;
  identities: boolean;
  maxShare: number;
  meta?: ReactNode;
  extra?: ReactNode;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const detail = useRequestDetail(ws, request.id, filters, open);
  const others = request.asks.filter((a) => a.ask !== request.title).slice(0, 3);
  return (
    <li className="px-5 py-4 [contain-intrinsic-size:auto_6rem] [content-visibility:auto]">
      <div className={GRID}>
        <span className="text-heading font-semibold text-ink-3">{rank}</span>
        <div className="min-w-0">
          <h3 className="text-body font-semibold text-ink">{request.title}</h3>
          <p className="mt-0.5 text-small text-ink-3">
            {request.record_count.toLocaleString()} ask{request.record_count === 1 ? "" : "s"}
            {others.length > 0 &&
              ` · Also asked as: ${others.map((a) => `“${a.ask}” (${String(a.n)})`).join(", ")}`}
          </p>
          {meta && <p className="mt-0.5 text-small text-ink-3">{meta}</p>}
          {request.low_confidence > 0 && (
            <p className="mt-0.5 text-small text-ink-3">
              {request.low_confidence} ask{request.low_confidence === 1 ? "" : "s"} taken from the
              customer’s own words (the model gave no valid summary).
            </p>
          )}
        </div>
        <span className="leading-tight">
          <span className="block text-body font-semibold text-ink">
            {reach(request, identities).toLocaleString()}
          </span>
          {identities && request.unknown_identity_records > 0 && (
            <span className="text-small text-ink-3">
              {request.identity_coverage === 0
                ? "no customer IDs"
                : `${percent(request.identity_coverage)} identified`}
            </span>
          )}
        </span>
        <span className="flex items-center gap-3 pt-1.5">
          <ShareBar share={request.share} max={maxShare} className="flex-1" />
          <span className="w-11 text-right text-small text-ink-2">{percent(request.share)}</span>
        </span>
        <span className="pt-0.5">
          <TrendLabel trend={request.trend} />
        </span>
        <span className="text-right">
          <Button
            variant="ghost"
            size="sm"
            className="-mr-2 text-ink-2"
            aria-expanded={open}
            onClick={() => {
              setOpen((v) => !v);
            }}
          >
            {open ? "Hide requests" : "Show requests"}
            <ChevronDown
              className={cn("transition-transform duration-150", open && "rotate-180")}
              aria-hidden
            />
          </Button>
        </span>
      </div>
      {open && (
        <div className="mt-4 ml-14 space-y-3">
          <div className="flex flex-wrap gap-2">
            <GeneratePrdButton kind="request" id={request.id} />
            <GeneratePrdButton kind="request" id={request.id} stories />
          </div>
          {detail.isPending && <Skeleton className="h-16 w-full" />}
          {detail.isError && (
            <ErrorAlert
              error={detail.error}
              title="Requests could not load"
              onRetry={() => void detail.refetch()}
            />
          )}
          {detail.data &&
            (detail.data.evidence.length > 0 ? (
              detail.data.evidence.map((e) => <EvidenceQuote key={e.record_id} item={e} compact />)
            ) : (
              <p className="text-small text-ink-3">No quotes in this period.</p>
            ))}
          {extra}
        </div>
      )}
    </li>
  );
}

/** Feature-request groups as one ranked table; it scrolls inside its box on small screens. */
export function RequestTable({
  requests,
  identities,
  ws,
  filters,
  empty,
  heading = "Feature requests",
  rankedBy,
  showAll = false,
  meta,
  extra,
  openId,
}: {
  requests: RequestOut[];
  identities: boolean;
  ws: string;
  filters: InsightsFilters;
  empty: string;
  heading?: string;
  /** What the table is ordered by, when not by reach (the Requests page sorts). */
  rankedBy?: string;
  /** Every group, a page at a time, without "Show all" (the Requests page). */
  showAll?: boolean;
  /** A line under each group's title. */
  meta?: (request: RequestOut) => ReactNode;
  /** More sections when a group is opened. */
  extra?: (request: RequestOut) => ReactNode;
  /** A group to show opened (a link to it, from the Assistant). */
  openId?: string | undefined;
}) {
  const [all, setAll] = useState(showAll);
  const [limit, setLimit] = useState(PAGE);
  // A linked group is always drawn, wherever it ranks.
  const visible = showAll
    ? Math.max(limit, requests.findIndex((r) => r.id === openId) + 1)
    : all
      ? requests.length
      : TOP_REQUESTS;
  const shown = requests.slice(0, visible);
  const left = requests.length - shown.length;
  const maxShare = Math.max(0, ...requests.map((r) => r.share));
  return (
    <section aria-labelledby="requests-heading" className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="requests-heading" className="text-section font-semibold">
          {heading}
        </h2>
        {requests.length > 0 && (
          <p className="text-small text-ink-3">
            {requests.length.toLocaleString()} group{requests.length === 1 ? "" : "s"}, ranked by{" "}
            {rankedBy ?? (identities ? "customers" : "asks")}
          </p>
        )}
      </div>
      {requests.length === 0 ? (
        <div className="rounded-xl border bg-card">
          <EmptyState compact title={empty} />
        </div>
      ) : (
        <div className="overflow-hidden rounded-xl border bg-card">
          <div className="overflow-x-auto">
            <div className="min-w-[52rem]">
              <div
                aria-hidden
                className={cn(GRID, "border-b px-5 py-3 text-small font-medium text-ink-3")}
              >
                <span>#</span>
                <span>Request</span>
                <span>{identities ? "Customers" : "Asks"}</span>
                <span>Share of feedback</span>
                <span>Trend</span>
                <span />
              </div>
              <ul className="divide-y">
                {shown.map((r, i) => (
                  <RequestRow
                    key={r.id}
                    request={r}
                    rank={i + 1}
                    ws={ws}
                    filters={filters}
                    identities={identities}
                    maxShare={maxShare}
                    meta={meta?.(r)}
                    extra={extra?.(r)}
                    defaultOpen={r.id === openId}
                  />
                ))}
              </ul>
            </div>
          </div>
          {showAll && left > 0 && (
            <div className="flex flex-wrap items-center gap-3 border-t px-5 py-3">
              <Button
                variant="ghost"
                size="sm"
                className="-ml-2 font-medium text-accent-text"
                onClick={() => {
                  setLimit(visible + PAGE);
                }}
              >
                Show {Math.min(PAGE, left)} more
              </Button>
              <span className="text-small text-ink-3">
                {shown.length.toLocaleString()} of {requests.length.toLocaleString()} shown
              </span>
            </div>
          )}
          {!showAll && requests.length > TOP_REQUESTS && (
            <div className="border-t px-5 py-3">
              <Button
                variant="ghost"
                size="sm"
                className="-ml-2 font-medium text-accent-text"
                aria-expanded={all}
                onClick={() => {
                  setAll((v) => !v);
                }}
              >
                {all
                  ? `Show the top ${String(TOP_REQUESTS)}`
                  : `Show all ${requests.length.toLocaleString()} groups`}
              </Button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
