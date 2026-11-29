import { ChevronDown, Minus, Quote, TrendingDown, TrendingUp } from "lucide-react";
import { useId, useState, type ReactNode } from "react";

import { EmptyState } from "@/components/layout/EmptyState";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Panel } from "@/components/layout/Panel";
import { Stat, StatRow } from "@/components/layout/Stat";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { categoryLabels } from "@/features/analysis/queries";
import { formatDay, formatWhen } from "@/features/imports/labels";
import { percent } from "@/features/insights/format";
import { OpenRecordContext, useOpenRecord } from "@/features/insights/openRecord";
import { useInsights, useRequestDetail, useThemeDetail } from "@/features/insights/queries";
import { RecordDrawer } from "@/features/insights/RecordDrawer";
import { WeeklyChart } from "@/features/insights/WeeklyChart";
import { sourceTypes } from "@/features/sources/fields";
import type {
  EvidenceOut,
  GroupStatsOut,
  InsightsFilters,
  InsightsOut,
  RequestOut,
  ThemeOut,
  Trend,
} from "@/lib/api/types";
import { cn } from "@/lib/utils";

const trendMeta: Record<Trend, { icon: typeof Minus; label: string }> = {
  up: { icon: TrendingUp, label: "Rising" },
  down: { icon: TrendingDown, label: "Falling" },
  flat: { icon: Minus, label: "Steady" },
};

/** Requests shown before "Show all": the head of the ranking, where decisions are made. */
const TOP_REQUESTS = 10;

const sourceLabel = (v: string) => sourceTypes.find((t) => t.value === v)?.label ?? v;

/** Rank by known customers (reach), then by records (CR-18: unknown identities are not customers). */
function byReach<T extends GroupStatsOut>(items: T[]): T[] {
  return [...items].sort(
    (a, b) => b.known_customers - a.known_customers || b.record_count - a.record_count,
  );
}

function TrendLabel({ trend, attention = false }: { trend: Trend; attention?: boolean }) {
  const meta = trendMeta[trend];
  const Icon = meta.icon;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 text-small whitespace-nowrap",
        attention && trend === "up"
          ? "font-medium text-evidence-foreground"
          : "text-muted-foreground",
      )}
    >
      <Icon className="size-3.5" aria-hidden />
      {meta.label}
    </span>
  );
}

/** Reach: known customers when the data has identities, otherwise records (never invented). */
function Reach({ stats, identities }: { stats: GroupStatsOut; identities: boolean }) {
  if (!identities) {
    return (
      <span className="tabular text-body font-semibold">{stats.record_count.toLocaleString()}</span>
    );
  }
  return (
    <span className="flex flex-col">
      <span className="tabular text-body font-semibold">
        {stats.known_customers.toLocaleString()}
      </span>
      {stats.unknown_identity_records > 0 && (
        <span className="text-caption whitespace-nowrap text-muted-foreground">
          {percent(stats.identity_coverage)} identified
        </span>
      )}
    </span>
  );
}

function ShareBar({ share, max }: { share: number; max: number }) {
  return (
    <span className="flex items-center gap-2">
      <span className="tabular w-9 text-right text-small">{percent(share)}</span>
      <span className="h-1.5 w-20 overflow-hidden rounded-full bg-muted" aria-hidden>
        <span
          className="block h-full rounded-full bg-primary"
          style={{ width: `${String(max > 0 ? Math.max(4, (share / max) * 100) : 0)}%` }}
        />
      </span>
    </span>
  );
}

/** One quote, attributed: record reference, source, date and rating. Masked text only. */
function EvidenceQuote({ item, clamp = false }: { item: EvidenceOut; clamp?: boolean }) {
  const openRecord = useOpenRecord();
  return (
    <figure className="flex gap-3 border-l-2 border-evidence/60 py-0.5 pl-3">
      <Quote className="mt-1 size-3.5 shrink-0 text-evidence" aria-hidden />
      <div className="min-w-0 space-y-1">
        <blockquote className={cn("text-small break-words", clamp && "line-clamp-2")}>
          “{item.text}”
        </blockquote>
        <figcaption className="text-caption text-muted-foreground">
          <button
            type="button"
            aria-label={`Open record E-${item.record_id.slice(0, 6)}`}
            className="rounded font-medium text-primary underline-offset-2 hover:underline"
            onClick={() => {
              openRecord(item.record_id);
            }}
          >
            E-{item.record_id.slice(0, 6)}
          </button>{" "}
          · {sourceLabel(item.source_type)}
          {item.occurred_at && <> · {formatDay(item.occurred_at)}</>}
          {item.rating !== null && (
            <>
              {" "}
              ·{" "}
              <span aria-label={`${String(item.rating)} of 5 stars`}>
                {"★".repeat(item.rating)}
              </span>
            </>
          )}
          {item.cited && <> · cited in the theme name</>}
        </figcaption>
      </div>
    </figure>
  );
}

function EvidenceList({ items }: { items: EvidenceOut[] }) {
  if (items.length === 0) {
    return <p className="text-small text-muted-foreground">No quotes in this period.</p>;
  }
  return (
    <div className="space-y-3">
      {items.map((e) => (
        <EvidenceQuote key={e.record_id} item={e} />
      ))}
    </div>
  );
}

const ROW_GRID =
  "grid grid-cols-[2rem_minmax(0,1fr)_auto] items-start gap-x-4 gap-y-2 md:grid-cols-[2rem_minmax(0,1fr)_6rem_8.5rem_6rem_auto]";

function ListHeader({ first, identities }: { first: string; identities: boolean }) {
  return (
    <div
      aria-hidden
      className={cn(
        ROW_GRID,
        "hidden border-b px-5 py-2.5 text-caption font-medium text-muted-foreground md:grid",
      )}
    >
      <span className="text-right">#</span>
      <span>{first}</span>
      <span>{identities ? "Customers" : "Records"}</span>
      <span>Share of feedback</span>
      <span>Trend</span>
      <span>Last 12 weeks</span>
    </div>
  );
}

function ThemeRow({
  theme,
  rank,
  ws,
  filters,
  identities,
  maxShare,
}: {
  theme: ThemeOut;
  rank: number;
  ws: string;
  filters: InsightsFilters;
  identities: boolean;
  maxShare: number;
}) {
  const [open, setOpen] = useState(false);
  const detail = useThemeDetail(ws, theme.id, filters, open);
  const negative = theme.sentiment["negative"] ?? 0;
  const categories = Object.entries(theme.categories).sort(([, a], [, b]) => b - a);
  const top = theme.evidence.find((e) => e.cited) ?? theme.evidence[0];
  return (
    <li className="px-5 py-4">
      <div className={ROW_GRID}>
        <span className="tabular pt-0.5 text-right text-small text-muted-foreground">{rank}</span>
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-body font-semibold">{theme.name}</h3>
            {theme.pain_point && <Badge variant="evidence">Pain point</Badge>}
            {theme.vocal_flag && <Badge variant="outline">Mostly one customer</Badge>}
          </div>
          {theme.description && (
            <p className="mt-0.5 line-clamp-2 text-small text-muted-foreground">
              {theme.description}
            </p>
          )}
        </div>
        <span className="hidden md:block">
          <Reach stats={theme} identities={identities} />
        </span>
        <span className="hidden pt-0.5 md:block">
          <ShareBar share={theme.share} max={maxShare} />
        </span>
        <span className="pt-0.5">
          <TrendLabel trend={theme.trend} attention={theme.pain_point} />
        </span>
        <span className="hidden pt-1 md:block">
          <WeeklyChart weeks={theme.weekly} label={`Weekly records for ${theme.name}`} compact />
        </span>
      </div>

      <div className="mt-3 space-y-3 md:ml-12">
        {!open && top && <EvidenceQuote item={top} clamp />}
        {open && (
          <div className="space-y-4 rounded-lg bg-surface p-4">
            <p className="flex flex-wrap gap-x-4 gap-y-1 text-small text-muted-foreground">
              <span>
                <span className="tabular font-medium text-foreground">
                  {theme.record_count.toLocaleString()}
                </span>{" "}
                records · {percent(theme.share)} of feedback
              </span>
              <span>
                {theme.known_customers.toLocaleString()} customer
                {theme.known_customers === 1 ? "" : "s"}
                {theme.unknown_identity_records > 0 &&
                  ` · ${theme.unknown_identity_records.toLocaleString()} unknown identity (${percent(theme.identity_coverage)} identified)`}
              </span>
              <span>{percent(negative / theme.record_count)} negative</span>
              <span>
                {categories
                  .slice(0, 3)
                  .map(([c, n]) => `${categoryLabels[c] ?? c} ${String(n)}`)
                  .join(" · ")}
              </span>
            </p>
            {detail.isPending && <Skeleton className="h-24 w-full" />}
            {detail.isError && (
              <ErrorAlert
                error={detail.error}
                title="More evidence could not load"
                onRetry={() => void detail.refetch()}
              />
            )}
            {detail.data && (
              <>
                <EvidenceList items={detail.data.evidence} />
                <div>
                  <p className="mb-2 text-caption font-medium text-muted-foreground">
                    Records per week
                  </p>
                  <WeeklyChart
                    weeks={detail.data.weekly}
                    label={`Weekly records for ${theme.name}`}
                  />
                  {detail.data.undated > 0 && (
                    <p className="mt-1 text-caption text-muted-foreground">
                      {detail.data.undated.toLocaleString()} records have no date.
                    </p>
                  )}
                </div>
              </>
            )}
          </div>
        )}
        <Button
          variant="ghost"
          size="sm"
          className="-ml-2 text-muted-foreground"
          aria-expanded={open}
          onClick={() => {
            setOpen((v) => !v);
          }}
        >
          <ChevronDown
            className={cn("transition-transform duration-150", open && "rotate-180")}
            aria-hidden
          />
          {open ? "Show less" : "Show more evidence"}
        </Button>
      </div>
    </li>
  );
}

function RequestRow({
  request,
  rank,
  ws,
  filters,
  identities,
  maxShare,
}: {
  request: RequestOut;
  rank: number;
  ws: string;
  filters: InsightsFilters;
  identities: boolean;
  maxShare: number;
}) {
  const [open, setOpen] = useState(false);
  const detail = useRequestDetail(ws, request.id, filters, open);
  const others = request.asks.filter((a) => a.ask !== request.title).slice(0, 3);
  return (
    <li className="px-5 py-3.5">
      <div className={ROW_GRID}>
        <span className="tabular pt-0.5 text-right text-small text-muted-foreground">{rank}</span>
        <div className="min-w-0">
          <h3 className="text-body font-medium">{request.title}</h3>
          <p className="text-caption text-muted-foreground">
            {request.record_count.toLocaleString()} ask{request.record_count === 1 ? "" : "s"}
            {others.length > 0 &&
              ` · Also asked as: ${others.map((a) => `“${a.ask}” (${String(a.n)})`).join(", ")}`}
          </p>
          {request.low_confidence > 0 && (
            <p className="text-caption text-muted-foreground">
              {request.low_confidence} ask{request.low_confidence === 1 ? "" : "s"} taken from the
              customer’s own words (the model gave no valid summary).
            </p>
          )}
        </div>
        <span className="hidden md:block">
          <Reach stats={request} identities={identities} />
        </span>
        <span className="hidden pt-0.5 md:block">
          <ShareBar share={request.share} max={maxShare} />
        </span>
        <span className="pt-0.5">
          <TrendLabel trend={request.trend} />
        </span>
        <span className="hidden pt-1 md:block">
          <WeeklyChart
            weeks={request.weekly}
            label={`Weekly requests for ${request.title}`}
            compact
          />
        </span>
      </div>
      <div className="mt-1 md:ml-12">
        {open && (
          <div className="mt-2 mb-1 rounded-lg bg-surface p-4">
            {detail.isPending && <Skeleton className="h-16 w-full" />}
            {detail.isError && (
              <ErrorAlert
                error={detail.error}
                title="Requests could not load"
                onRetry={() => void detail.refetch()}
              />
            )}
            {detail.data && <EvidenceList items={detail.data.evidence} />}
          </div>
        )}
        <Button
          variant="ghost"
          size="sm"
          className="-ml-2 text-muted-foreground"
          aria-expanded={open}
          onClick={() => {
            setOpen((v) => !v);
          }}
        >
          <ChevronDown
            className={cn("transition-transform duration-150", open && "rotate-180")}
            aria-hidden
          />
          {open ? "Hide requests" : "Show requests"}
        </Button>
      </div>
    </li>
  );
}

function FilterBar({
  filters,
  data,
  onChange,
}: {
  filters: InsightsFilters;
  data: InsightsOut | undefined;
  onChange: (next: InsightsFilters) => void;
}) {
  const id = useId();
  const active = Boolean(
    filters.from ?? filters.to ?? filters.source_type ?? filters.pain_points_only,
  );
  const set = (patch: InsightsFilters) => {
    const merged = { ...filters, ...patch };
    // Empty values mean "no filter": keep only the ones that are set.
    onChange(Object.fromEntries(Object.entries(merged).filter(([, v]) => v !== "" && v !== false)));
  };
  const label = "text-small text-muted-foreground";
  return (
    <div role="group" aria-label="Filters" className="flex flex-wrap items-center gap-x-5 gap-y-3">
      <div className="flex items-center gap-2">
        <label htmlFor={`${id}-from`} className={label}>
          From
        </label>
        <Input
          id={`${id}-from`}
          type="date"
          className="h-8 w-36"
          value={filters.from ?? ""}
          min={data?.date_range.from ?? undefined}
          max={filters.to ?? data?.date_range.to ?? undefined}
          onChange={(e) => {
            set({ from: e.target.value });
          }}
        />
        <label htmlFor={`${id}-to`} className={label}>
          To
        </label>
        <Input
          id={`${id}-to`}
          type="date"
          className="h-8 w-36"
          value={filters.to ?? ""}
          min={filters.from ?? data?.date_range.from ?? undefined}
          max={data?.date_range.to ?? undefined}
          onChange={(e) => {
            set({ to: e.target.value });
          }}
        />
      </div>
      <div className="flex items-center gap-2">
        <label htmlFor={`${id}-source`} className={label}>
          Source
        </label>
        <NativeSelect
          id={`${id}-source`}
          className="h-8 w-44"
          value={filters.source_type ?? ""}
          onChange={(e) => {
            set({ source_type: e.target.value });
          }}
        >
          <option value="">All sources</option>
          {(data?.source_types ?? []).map((s) => (
            <option key={s} value={s}>
              {sourceLabel(s)}
            </option>
          ))}
        </NativeSelect>
      </div>
      <label className="flex items-center gap-2 text-small">
        <input
          type="checkbox"
          className="size-4 accent-[var(--color-primary)]"
          checked={Boolean(filters.pain_points_only)}
          onChange={(e) => {
            set({ pain_points_only: e.target.checked });
          }}
        />
        Pain points only
      </label>
      {active && (
        <Button
          variant="ghost"
          size="sm"
          onClick={() => {
            onChange({});
          }}
        >
          Clear filters
        </Button>
      )}
    </div>
  );
}

function Section({
  id,
  title,
  aside,
  children,
}: {
  id: string;
  title: string;
  aside?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section aria-labelledby={id} className="space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id={id} className="text-title font-semibold tracking-[-0.01em]">
          {title}
        </h2>
        {aside && <div className="text-small text-muted-foreground">{aside}</div>}
      </div>
      {children}
    </section>
  );
}

/**
 * Insights (D12 UI-11 with the theme list of UI-06): themes and pain points ranked by how
 * many customers raise them, each with its trend and an attributed quote, then the
 * feature-request groups in the same ranking. Every figure comes from the API; quotes are
 * masked customer text.
 */
export function InsightsView({ ws, rerunning }: { ws: string; rerunning: boolean }) {
  const [filters, setFilters] = useState<InsightsFilters>({});
  const [allRequests, setAllRequests] = useState(false);
  const [openRecord, setOpenRecord] = useState<string | null>(null);
  const insights = useInsights(ws, filters);
  const data = insights.data;

  const themes = data ? byReach(data.themes) : [];
  const requests = data ? byReach(data.requests) : [];
  const identities = [...themes, ...requests].some((g) => g.known_customers > 0);
  const maxThemeShare = Math.max(0, ...themes.map((t) => t.share));
  const maxRequestShare = Math.max(0, ...requests.map((r) => r.share));
  const shownRequests = allRequests ? requests : requests.slice(0, TOP_REQUESTS);
  const coverage =
    data && data.records_analysed > 0
      ? (data.records_analysed - data.unassigned) / data.records_analysed
      : null;

  return (
    <OpenRecordContext.Provider value={setOpenRecord}>
      <div className="space-y-8" aria-busy={insights.isFetching}>
        <RecordDrawer
          ws={ws}
          recordId={openRecord}
          onClose={() => {
            setOpenRecord(null);
          }}
        />
        <FilterBar filters={filters} data={data} onChange={setFilters} />
        {insights.isError && (
          <ErrorAlert
            error={insights.error}
            title="Insights could not load"
            onRetry={() => void insights.refetch()}
          />
        )}
        {insights.isPending && (
          <div className="space-y-6" aria-label="Loading insights">
            <Skeleton className="h-[92px] w-full rounded-xl" />
            <Skeleton className="h-72 w-full rounded-xl" />
          </div>
        )}
        {data && (
          <div
            className={cn(
              "space-y-10 transition-opacity duration-150",
              insights.isFetching && "opacity-60",
            )}
          >
            {rerunning && (
              <p className="text-small text-muted-foreground" role="status">
                A new analysis is running; these are the previous results.
              </p>
            )}
            <div className="space-y-2">
              <StatRow>
                <Stat label="Feedback analysed" value={data.records_analysed.toLocaleString()} />
                <Stat
                  label="Pain points"
                  value={data.pain_points.toLocaleString()}
                  tone={data.pain_points > 0 ? "attention" : "default"}
                />
                <Stat label="Themes" value={data.themes.length.toLocaleString()} />
                <Stat label="Request groups" value={data.requests.length.toLocaleString()} />
                {coverage !== null && (
                  <Stat
                    label="In a theme"
                    value={percent(coverage)}
                    hint={`${(data.records_analysed - data.unassigned).toLocaleString()} of ${data.records_analysed.toLocaleString()} records`}
                  />
                )}
              </StatRow>
              {data.run_finished_at && (
                <p className="text-caption text-muted-foreground">
                  From the analysis of {formatWhen(data.run_finished_at)}
                  {data.date_range.from && data.date_range.to && (
                    <>
                      {" "}
                      · feedback dated {formatDay(data.date_range.from)} to{" "}
                      {formatDay(data.date_range.to)}
                    </>
                  )}
                  {!identities && " · no customer IDs in this data, so reach is shown in records"}
                </p>
              )}
            </div>

            <Section
              id="themes-heading"
              title={filters.pain_points_only ? "Pain points" : "Pain points and themes"}
              aside={
                data.unassigned > 0 &&
                `Unassigned: ${data.unassigned.toLocaleString()} records fit no theme`
              }
            >
              {data.records_analysed === 0 ? (
                <Panel>
                  <EmptyState
                    compact
                    title="No feedback matches these filters."
                    description="Widen the dates or choose all sources."
                  />
                </Panel>
              ) : themes.length === 0 ? (
                <Panel>
                  <EmptyState
                    compact
                    title={filters.pain_points_only ? "No pain points here" : "No themes yet"}
                    description={
                      filters.pain_points_only
                        ? "No theme here is mostly problems or negative feedback."
                        : "Themes need at least 10 analysed records with something in common."
                    }
                  />
                </Panel>
              ) : (
                <Panel className="overflow-hidden">
                  <ListHeader first="Theme" identities={identities} />
                  <ul className="divide-y">
                    {themes.map((t, i) => (
                      <ThemeRow
                        key={t.id}
                        theme={t}
                        rank={i + 1}
                        ws={ws}
                        filters={filters}
                        identities={identities}
                        maxShare={maxThemeShare}
                      />
                    ))}
                  </ul>
                </Panel>
              )}
            </Section>

            <Section
              id="requests-heading"
              title="Feature requests"
              aside={
                requests.length > 0 &&
                `${requests.length.toLocaleString()} group${requests.length === 1 ? "" : "s"}, ranked by ${identities ? "customers" : "asks"}`
              }
            >
              {requests.length === 0 ? (
                <Panel>
                  <EmptyState
                    compact
                    title={`No feature requests in ${data.records_analysed === 0 ? "these filters" : "this analysis"}.`}
                  />
                </Panel>
              ) : (
                <Panel className="overflow-hidden">
                  <ListHeader first="Request" identities={identities} />
                  <ul className="divide-y">
                    {shownRequests.map((r, i) => (
                      <RequestRow
                        key={r.id}
                        request={r}
                        rank={i + 1}
                        ws={ws}
                        filters={filters}
                        identities={identities}
                        maxShare={maxRequestShare}
                      />
                    ))}
                  </ul>
                  {requests.length > TOP_REQUESTS && (
                    <div className="border-t bg-surface px-5 py-2.5">
                      <Button
                        variant="ghost"
                        size="sm"
                        className="-ml-2"
                        aria-expanded={allRequests}
                        onClick={() => {
                          setAllRequests((v) => !v);
                        }}
                      >
                        {allRequests
                          ? `Show the top ${String(TOP_REQUESTS)}`
                          : `Show all ${requests.length.toLocaleString()} groups`}
                      </Button>
                    </div>
                  )}
                </Panel>
              )}
            </Section>
          </div>
        )}
      </div>
    </OpenRecordContext.Provider>
  );
}
