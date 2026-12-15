import { Activity } from "lucide-react";
import { useState, type SyntheticEvent } from "react";
import { Link, useSearchParams } from "react-router";

import { EmptyState } from "@/components/layout/EmptyState";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { PageHeader } from "@/components/layout/PageHeader";
import { Panel, PanelHeader } from "@/components/layout/Panel";
import { Stat, StatRow } from "@/components/layout/Stat";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatDay } from "@/features/imports/labels";
import { MAX_SERIES, SERIES_SWATCHES, dimensionLabel, formatValue } from "@/features/metrics/chart";
import { MetricChart } from "@/features/metrics/MetricChart";
import {
  useMetricSeries,
  useMetrics,
  useRegisterRelease,
  useReleases,
} from "@/features/metrics/queries";
import { useActiveWorkspace } from "@/features/workspaces/active";
import { ApiError } from "@/lib/api/client";
import type { MetricOut, SeriesOut } from "@/lib/api/types";

function SeriesTable({ data }: { data: SeriesOut }) {
  return (
    <div className="overflow-x-auto">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Date</TableHead>
            {data.series.map((s) => (
              <TableHead key={s.dimension} className="text-right">
                {dimensionLabel(s.dimension)}
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {data.dates.map((d, i) => (
            <TableRow key={d}>
              <TableCell>{formatDay(d)}</TableCell>
              {data.series.map((s) => {
                const v = s.points[i]?.value ?? null;
                return (
                  <TableCell key={s.dimension} className="tabular text-right">
                    {v === null ? <span className="text-ink-3">No data</span> : formatValue(v)}
                  </TableCell>
                );
              })}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

function MetricPanel({ ws, metric }: { ws: string; metric: MetricOut }) {
  const series = useMetricSeries(ws, metric.id);
  const [table, setTable] = useState(false);
  const data = series.data;
  const dims = metric.dimensions;
  return (
    <Panel aria-labelledby="metric-heading">
      <PanelHeader
        id="metric-heading"
        title={metric.name}
        description={
          metric.first_on && metric.last_on
            ? `${formatDay(metric.first_on)} to ${formatDay(metric.last_on)}`
            : "No values yet"
        }
        actions={
          <Button
            variant="outline"
            size="sm"
            aria-pressed={table}
            onClick={() => {
              setTable((t) => !t);
            }}
          >
            {table ? "Show chart" : "Show table"}
          </Button>
        }
      />
      <div className="space-y-4 px-6 py-5">
        {series.isPending && <Skeleton className="h-56 w-full" aria-label="Loading the series" />}
        {series.isError && (
          <ErrorAlert
            error={series.error}
            title="The series could not load"
            onRetry={() => void series.refetch()}
          />
        )}
        {data && (
          <>
            <StatRow>
              <Stat label="Values" value={metric.observations.toLocaleString()} />
              <Stat label="Dates" value={data.dates.length.toLocaleString()} />
              <Stat label="Missing values" value={data.missing_points.toLocaleString()} />
              <Stat label="Releases shown" value={data.releases.length.toLocaleString()} />
            </StatRow>
            {dims.length > 1 && (
              <ul className="flex flex-wrap gap-x-4 gap-y-1 text-small" aria-label="Legend">
                {dims.slice(0, MAX_SERIES).map((d, i) => (
                  <li key={d} className="flex items-center gap-1.5">
                    <span
                      className={`inline-block h-0.5 w-4 rounded ${SERIES_SWATCHES[i] ?? ""}`}
                    />
                    {dimensionLabel(d)}
                  </li>
                ))}
              </ul>
            )}
            {table ? <SeriesTable data={data} /> : <MetricChart data={data} dimensions={dims} />}
            <p className="text-small text-muted-foreground">
              {data.missing_points > 0
                ? `${data.missing_points.toLocaleString()} missing ${data.missing_points === 1 ? "value is" : "values are"} shown as a break in the line and "No data" in the table; nothing is filled in.`
                : "Every dimension has a value on every date."}
              {!table && dims.length > MAX_SERIES && (
                <>
                  {" "}
                  The chart shows the first {MAX_SERIES} of {dims.length} dimensions; the table
                  shows all.
                </>
              )}
            </p>
          </>
        )}
      </div>
    </Panel>
  );
}

function ReleaseForm({ ws }: { ws: string }) {
  const register = useRegisterRelease(ws);
  const [version, setVersion] = useState("");
  const [day, setDay] = useState("");
  const [notes, setNotes] = useState("");
  const submit = (e: SyntheticEvent) => {
    e.preventDefault();
    register.mutate(
      { version: version.trim(), released_on: day, notes: notes.trim() || null },
      {
        onSuccess: () => {
          setVersion("");
          setDay("");
          setNotes("");
        },
      },
    );
  };
  const conflict = register.error instanceof ApiError && register.error.status === 409;
  return (
    <form
      onSubmit={submit}
      className="space-y-3 border-t px-6 py-4"
      aria-label="Register a release"
    >
      <div className="grid gap-3 sm:grid-cols-[1fr_1fr]">
        <div>
          <Label htmlFor="release-version">Version</Label>
          <Input
            id="release-version"
            required
            maxLength={40}
            value={version}
            onChange={(e) => {
              setVersion(e.target.value);
            }}
          />
        </div>
        <div>
          <Label htmlFor="release-date">Release date</Label>
          <Input
            id="release-date"
            type="date"
            required
            value={day}
            onChange={(e) => {
              setDay(e.target.value);
            }}
          />
        </div>
      </div>
      <div>
        <Label htmlFor="release-notes">Notes (optional)</Label>
        <Input
          id="release-notes"
          maxLength={500}
          value={notes}
          onChange={(e) => {
            setNotes(e.target.value);
          }}
        />
      </div>
      {register.isError && (
        <ErrorAlert
          error={register.error}
          title={conflict ? "That version is already registered" : "The release was not saved"}
        />
      )}
      <Button type="submit" disabled={register.isPending || !version.trim() || !day}>
        {register.isPending ? "Saving…" : "Register release"}
      </Button>
    </form>
  );
}

function ReleasesPanel({ ws, canEdit }: { ws: string; canEdit: boolean }) {
  const releases = useReleases(ws);
  return (
    <Panel aria-labelledby="releases-heading">
      <PanelHeader
        id="releases-heading"
        title="Releases"
        description="Marked on every chart at their dates."
      />
      <div className="px-6 py-4">
        {releases.isPending && <Skeleton className="h-16 w-full" aria-label="Loading releases" />}
        {releases.isError && (
          <ErrorAlert
            error={releases.error}
            title="Releases could not load"
            onRetry={() => void releases.refetch()}
          />
        )}
        {releases.data?.items.length === 0 && (
          <p className="text-small text-muted-foreground">No releases registered yet.</p>
        )}
        {releases.data && releases.data.items.length > 0 && (
          <ul className="divide-y">
            {releases.data.items.map((r) => (
              <li key={r.id} className="py-2">
                <p className="text-small font-medium">
                  {r.version}{" "}
                  <span className="font-normal text-muted-foreground">
                    · {formatDay(r.released_on)}
                  </span>
                </p>
                {r.notes && <p className="text-small text-muted-foreground">{r.notes}</p>}
              </li>
            ))}
          </ul>
        )}
      </div>
      {canEdit && <ReleaseForm ws={ws} />}
    </Panel>
  );
}

/**
 * Metrics (IMP-73, SRS §3.3): imported product metrics over time, by dimension, with
 * release markers. Values are the stored observations only; a missing one stays missing.
 */
export function MetricsPage() {
  const { active } = useActiveWorkspace();
  const ws = active?.workspace_id;
  const metrics = useMetrics(ws);
  const [params, setParams] = useSearchParams();

  const header = (
    <PageHeader
      title="Metrics"
      description="Product usage imported from your analytics, by date and dimension, with releases marked."
    />
  );

  if (!active || !ws) {
    return (
      <>
        {header}
        <div className="rounded-xl border bg-card">
          <EmptyState
            title="No workspace yet"
            description="Metrics belong to a workspace. Create one, then import a metrics file."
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
  if (metrics.isPending) {
    return (
      <>
        {header}
        <Skeleton className="h-96 w-full rounded-xl" aria-label="Loading metrics" />
      </>
    );
  }
  if (metrics.isError) {
    return (
      <>
        {header}
        <ErrorAlert
          error={metrics.error}
          title="Metrics could not load"
          onRetry={() => void metrics.refetch()}
        />
      </>
    );
  }
  const items = metrics.data.items;
  const canEdit = active.role !== "viewer";
  const selected = items.find((m) => m.id === params.get("metric")) ?? items[0];
  return (
    <>
      {header}
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="space-y-6">
          {items.length === 0 || !selected ? (
            <div className="rounded-xl border bg-card">
              <EmptyState
                icon={Activity}
                title="No product metrics yet"
                description="Import a CSV with a metric name, a date and a value per row (source type Product metrics). Nothing is shown until real values are imported."
                action={
                  canEdit && (
                    <Button asChild>
                      <Link to="/imports">Import metrics</Link>
                    </Button>
                  )
                }
              />
            </div>
          ) : (
            <>
              <div className="w-72">
                <Label htmlFor="metric-select">Metric</Label>
                <NativeSelect
                  id="metric-select"
                  value={selected.id}
                  onChange={(e) => {
                    setParams({ metric: e.target.value }, { replace: true });
                  }}
                >
                  {items.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name}
                    </option>
                  ))}
                </NativeSelect>
              </div>
              <MetricPanel key={selected.id} ws={ws} metric={selected} />
            </>
          )}
        </div>
        <ReleasesPanel ws={ws} canEdit={canEdit} />
      </div>
    </>
  );
}
