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
import { useThemeDetail, useThemes } from "@/features/insights/queries";
import { RecordDrawer } from "@/features/insights/RecordDrawer";
import { ThemeExplorer } from "@/features/insights/ThemeExplorer";
import { usePriorities } from "@/features/priorities/queries";
import { useActiveWorkspace } from "@/features/workspaces/active";
import type { ThemeOut, Trend } from "@/lib/api/types";

const NO_FILTERS = {};

type Sort = "records" | "severity" | "trend";

const sortLabels: Record<Sort, string> = {
  records: "records",
  severity: "pain-point severity",
  trend: "trend",
};

/** Rising first: a growing problem needs attention before a fading one. */
const trendOrder: Record<Trend, number> = { up: 0, flat: 1, down: 2, undated: 3 };

function sortThemes(themes: ThemeOut[], sort: Sort): ThemeOut[] {
  const byRecords = (a: ThemeOut, b: ThemeOut) =>
    b.record_count - a.record_count || a.name.localeCompare(b.name);
  return [...themes].sort((a, b) => {
    if (sort === "severity") {
      return (
        Number(b.pain_point) - Number(a.pain_point) ||
        b.pain_share - a.pain_share ||
        byRecords(a, b)
      );
    }
    if (sort === "trend") return trendOrder[a.trend] - trendOrder[b.trend] || byRecords(a, b);
    return byRecords(a, b);
  });
}

function matches(theme: ThemeOut, query: string): boolean {
  const q = query.trim().toLowerCase();
  return !q || `${theme.name} ${theme.description ?? ""}`.toLowerCase().includes(q);
}

/** The Themes page's own dossier sections: where the theme stands, and all its records. */
function ThemeExtras({ ws, theme }: { ws: string; theme: ThemeOut }) {
  const detail = useThemeDetail(ws, theme.id, NO_FILTERS, true);
  return (
    <>
      {detail.isError && (
        <ErrorAlert
          error={detail.error}
          title="Its priority and PRDs could not load"
          onRetry={() => void detail.refetch()}
        />
      )}
      {!detail.isError && (
        <DecisionLinks
          kind="theme"
          id={theme.id}
          links={detail.data?.links}
          loading={detail.isPending}
        />
      )}
      <LinkedRecords ws={ws} group={{ theme_id: theme.id }} total={theme.record_count} />
    </>
  );
}

function ThemesView({ ws, themes }: { ws: string; themes: ThemeOut[] }) {
  const [params] = useSearchParams();
  const linked = params.get("theme") ?? undefined; // ?theme=<id> opens that theme (Assistant links)
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<Sort>("records");
  const [openRecord, setOpenRecord] = useState<string | null>(null);
  const shown = sortThemes(
    themes.filter((t) => matches(t, query)),
    sort,
  );
  const identities = themes.some((t) => t.known_customers > 0);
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
          <Label htmlFor="themes-search">Search themes</Label>
          <div className="relative">
            <Search
              className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-3"
              aria-hidden
            />
            <Input
              id="themes-search"
              type="search"
              className="pl-9"
              placeholder="Name or description"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
              }}
            />
          </div>
        </div>
        <div className="w-56">
          <Label htmlFor="themes-sort">Sort by</Label>
          <NativeSelect
            id="themes-sort"
            value={sort}
            onChange={(e) => {
              setSort(e.target.value as Sort);
            }}
          >
            <option value="records">Records</option>
            <option value="severity">Pain-point severity</option>
            <option value="trend">Trend (rising first)</option>
          </NativeSelect>
        </div>
      </div>
      {shown.length === 0 ? (
        <div className="rounded-xl border bg-card">
          <EmptyState
            compact
            title="No themes match"
            description="Try another word, or clear the search."
          />
        </div>
      ) : (
        <ThemeExplorer
          themes={shown}
          identities={identities}
          ws={ws}
          filters={NO_FILTERS}
          heading="Themes"
          aside={`${shown.length.toLocaleString()} of ${themes.length.toLocaleString()} themes`}
          rankedBy={sortLabels[sort]}
          defaultId={linked}
          extra={(theme) => <ThemeExtras key={theme.id} ws={ws} theme={theme} />}
        />
      )}
    </OpenRecordContext.Provider>
  );
}

/**
 * Themes (IMP-61): every theme of the current analysis, searchable and sortable, each with
 * its quotes, its records and where it stands on Priorities, PRDs and the roadmap.
 */
export function ThemesPage() {
  const { active } = useActiveWorkspace();
  const ws = active?.workspace_id;
  const themes = useThemes(ws);
  const run = usePriorities(ws);

  const header = (
    <PageHeader
      title="Themes"
      description="What customers talk about, grouped from the latest analysis. Open a theme for its quotes, every record behind it, and its priority, PRD and roadmap place."
    />
  );

  if (!active || !ws) {
    return (
      <>
        {header}
        <div className="rounded-xl border bg-card">
          <EmptyState
            title="No workspace yet"
            description="Themes belong to a workspace. Create one, import feedback and run the analysis."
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
  if (themes.isPending || run.isPending) {
    return (
      <>
        {header}
        <Skeleton className="h-96 w-full rounded-xl" aria-label="Loading themes" />
      </>
    );
  }
  if (themes.isError || run.isError) {
    const failed = themes.isError ? themes : run;
    return (
      <>
        {header}
        <ErrorAlert
          error={failed.error}
          title="Themes could not load"
          onRetry={() => void failed.refetch()}
        />
      </>
    );
  }
  if (!run.data.run_id) {
    return (
      <>
        {header}
        <div className="rounded-xl border bg-card">
          <EmptyState
            title="No analysis yet"
            description="Themes come from the analysis. Import feedback and run it from the dashboard."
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
  if (themes.data.items.length === 0) {
    return (
      <>
        {header}
        <div className="rounded-xl border bg-card">
          <EmptyState
            title="No themes in this analysis"
            description="No group of records was large and close enough to form a theme."
          />
        </div>
      </>
    );
  }
  return (
    <>
      {header}
      <ThemesView ws={ws} themes={themes.data.items} />
    </>
  );
}
