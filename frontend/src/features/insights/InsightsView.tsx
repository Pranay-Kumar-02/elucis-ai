import { useId, useState } from "react";

import { EmptyState } from "@/components/layout/EmptyState";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Stat, StatRow } from "@/components/layout/Stat";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDay, formatWhen } from "@/features/imports/labels";
import { FeedbackUsagePanel } from "@/features/metrics/FeedbackUsagePanel";
import { percent } from "@/features/insights/format";
import { ImportScopeSelect } from "@/features/insights/ImportScope";
import { useImportParam } from "@/features/insights/importParam";
import { buildHeadline } from "@/features/insights/headline";
import { OpenRecordContext } from "@/features/insights/openRecord";
import { useInsights } from "@/features/insights/queries";
import { byReach } from "@/features/insights/rank";
import { RecordDrawer } from "@/features/insights/RecordDrawer";
import { RequestTable } from "@/features/insights/RequestTable";
import { ThemeExplorer } from "@/features/insights/ThemeExplorer";
import { sourceTypes } from "@/features/sources/fields";
import type { InsightsFilters, InsightsOut } from "@/lib/api/types";
import { cn } from "@/lib/utils";

const sourceLabel = (v: string) => sourceTypes.find((t) => t.value === v)?.label ?? v;

function FilterBar({
  ws,
  filters,
  data,
  onChange,
}: {
  ws: string;
  filters: InsightsFilters;
  data: InsightsOut | undefined;
  onChange: (next: InsightsFilters) => void;
}) {
  const id = useId();
  const active = Boolean(
    filters.from ??
    filters.to ??
    filters.source_type ??
    filters.import_id ??
    filters.pain_points_only,
  );
  const set = (patch: InsightsFilters) => {
    const merged = { ...filters, ...patch };
    // Empty values mean "no filter": keep only the ones that are set.
    onChange(Object.fromEntries(Object.entries(merged).filter(([, v]) => v !== "" && v !== false)));
  };
  const label = "text-small text-ink-2";
  // Date filters only make sense when the analysed feedback has dates (the range covers the
  // whole run, not the current filter); a date filter already set stays visible to clear.
  const dated = Boolean(data?.date_range.from ?? filters.from ?? filters.to);
  return (
    <div
      role="group"
      aria-label="Filters"
      className="flex flex-wrap items-center gap-x-6 gap-y-3 rounded-xl border bg-card px-4 py-3"
    >
      {dated && (
        <div className="flex flex-wrap items-center gap-2">
          <label htmlFor={`${id}-from`} className={label}>
            From
          </label>
          <Input
            id={`${id}-from`}
            type="date"
            className="h-9 w-40"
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
            className="h-9 w-40"
            value={filters.to ?? ""}
            min={filters.from ?? data?.date_range.from ?? undefined}
            max={data?.date_range.to ?? undefined}
            onChange={(e) => {
              set({ to: e.target.value });
            }}
          />
        </div>
      )}
      <div className="flex items-center gap-2">
        <label htmlFor={`${id}-source`} className={label}>
          Source
        </label>
        <NativeSelect
          id={`${id}-source`}
          className="h-9 w-44"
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
      <ImportScopeSelect
        ws={ws}
        value={filters.import_id}
        onChange={(importId) => {
          set({ import_id: importId ?? "" });
        }}
      />
      <label className="flex items-center gap-2 text-small text-ink-2">
        <input
          type="checkbox"
          className="size-4 accent-[var(--color-lagoon)]"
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
          className="ml-auto font-medium text-lagoon"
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

function Headline({ data, themes }: { data: InsightsOut; themes: InsightsOut["themes"] }) {
  const { subject, claim, detail } = buildHeadline(data, themes);
  return (
    <header className="max-w-4xl space-y-3">
      {data.run_finished_at && (
        <p className="text-small text-ink-3">
          Analysis of {formatWhen(data.run_finished_at)} · {data.records_analysed.toLocaleString()}{" "}
          records
        </p>
      )}
      <h1 className="text-title font-semibold tracking-[-0.025em] text-balance text-ink sm:text-display">
        {subject ? (
          <>
            <span className={subject.pain_point ? "text-ember" : "text-lagoon"}>
              {subject.name}
            </span>
            {claim}
          </>
        ) : (
          "Insights"
        )}
      </h1>
      <p className="text-section font-normal text-ink-2">{detail}</p>
    </header>
  );
}

function Ledger({ data }: { data: InsightsOut }) {
  const inTheme = data.records_analysed - data.unassigned;
  const asks = data.requests.reduce((n, r) => n + r.record_count, 0);
  const { from, to } = data.date_range;
  return (
    <StatRow>
      <Stat
        label="Feedback analysed"
        value={data.records_analysed.toLocaleString()}
        hint={from && to ? `${formatDay(from)} to ${formatDay(to)}` : "Dates not in this source"}
      />
      <Stat
        label="Pain points"
        value={data.pain_points.toLocaleString()}
        tone={data.pain_points > 0 ? "attention" : "default"}
        hint="Themes that are mostly problems"
      />
      <Stat
        label="Themes"
        value={data.themes.length.toLocaleString()}
        hint="Feedback grouped by meaning"
      />
      <Stat
        label="Request groups"
        value={data.requests.length.toLocaleString()}
        hint={`${asks.toLocaleString()} asks, grouped`}
      />
      {data.records_analysed > 0 && (
        <Stat
          label="In a theme"
          value={percent(inTheme / data.records_analysed)}
          hint={`${inTheme.toLocaleString()} of ${data.records_analysed.toLocaleString()} records`}
        />
      )}
    </StatRow>
  );
}

/** The headline's place above the filters, so the filters do not move when it arrives. */
function LoadingHeadline() {
  return (
    <div className="max-w-4xl space-y-3" aria-hidden>
      <Skeleton className="h-4 w-56" />
      <Skeleton className="h-10 w-full" />
      <Skeleton className="h-10 w-2/3" />
      <Skeleton className="h-6 w-3/4" />
    </div>
  );
}

function LoadingInsights() {
  return (
    <div className="space-y-8" aria-label="Loading insights">
      <Skeleton className="h-[124px] w-full rounded-xl" />
      <div className="grid grid-cols-[minmax(0,1fr)] gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <Skeleton className="h-80 rounded-xl" />
        <Skeleton className="h-[28rem] rounded-xl" />
      </div>
    </div>
  );
}

/**
 * Insights (D12 UI-11 with the theme list of UI-06): a headline sentence built from the
 * figures, the key numbers as one ledger, themes as a ranked list beside the selected
 * theme's dossier, then the feature-request groups. Every figure comes from the API;
 * quotes are masked customer text.
 */
export function InsightsView({ ws, rerunning }: { ws: string; rerunning: boolean }) {
  const [own, setOwn] = useState<InsightsFilters>({});
  // The import is kept in the URL (IMP-83) so an import's report page can link to its view.
  const [importId, setImportId] = useImportParam();
  const filters: InsightsFilters = importId ? { ...own, import_id: importId } : own;
  const setFilters = ({ import_id, ...rest }: InsightsFilters) => {
    setOwn(rest);
    if (import_id !== importId) setImportId(import_id);
  };
  const [openRecord, setOpenRecord] = useState<string | null>(null);
  const insights = useInsights(ws, filters);
  const data = insights.data;

  const themes = data ? byReach(data.themes) : [];
  const requests = data ? byReach(data.requests) : [];
  const identities = [...themes, ...requests].some((g) => g.known_customers > 0);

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
        {insights.isError && (
          <ErrorAlert
            error={insights.error}
            title="Insights could not load"
            onRetry={() => void insights.refetch()}
          />
        )}
        {insights.isPending && <LoadingHeadline />}
        {data && <Headline data={data} themes={themes} />}
        <FilterBar ws={ws} filters={filters} data={data} onChange={setFilters} />
        {insights.isPending && <LoadingInsights />}
        {data && (
          <div
            className={cn(
              "space-y-10 transition-opacity duration-150",
              insights.isFetching && "opacity-60",
            )}
          >
            {rerunning && (
              <p className="text-small text-ink-3" role="status">
                A new analysis is running; these are the previous results.
              </p>
            )}
            <Ledger data={data} />

            {data.records_analysed === 0 ? (
              <div className="rounded-xl border bg-card">
                <EmptyState
                  compact
                  title="No feedback matches these filters."
                  description={
                    filters.import_id && !filters.from && !filters.to && !filters.source_type
                      ? "This import has no records in the latest analysis. Run the analysis again to include it."
                      : "Widen the dates or choose all sources and imports."
                  }
                />
              </div>
            ) : themes.length === 0 ? (
              <div className="rounded-xl border bg-card">
                <EmptyState
                  compact
                  title={filters.pain_points_only ? "No pain points here" : "No themes yet"}
                  description={
                    filters.pain_points_only
                      ? "No theme here is mostly problems or negative feedback."
                      : "Themes need at least 10 analysed records with something in common."
                  }
                />
              </div>
            ) : (
              <ThemeExplorer
                themes={themes}
                identities={identities}
                ws={ws}
                filters={filters}
                heading={filters.pain_points_only ? "Pain points" : "Pain points and themes"}
                defaultId={themes.find((t) => t.pain_point)?.id}
                aside={
                  data.unassigned > 0 &&
                  `Unassigned: ${data.unassigned.toLocaleString()} records fit no theme`
                }
              />
            )}

            <RequestTable
              requests={requests}
              identities={identities}
              ws={ws}
              filters={filters}
              empty={`No feature requests in ${data.records_analysed === 0 ? "these filters" : "this analysis"}.`}
            />

            <FeedbackUsagePanel ws={ws} />
          </div>
        )}
      </div>
    </OpenRecordContext.Provider>
  );
}
