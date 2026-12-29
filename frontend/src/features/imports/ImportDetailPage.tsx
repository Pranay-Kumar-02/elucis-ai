import { ArrowLeft, ArrowRight, CheckCircle2, Loader2, XCircle } from "lucide-react";
import { useId, useState } from "react";
import { Link, useParams } from "react-router";

import { EmptyState } from "@/components/layout/EmptyState";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { PageHeader } from "@/components/layout/PageHeader";
import { PipelineStages } from "@/components/pipeline/PipelineStages";
import { Panel, PanelHeader } from "@/components/layout/Panel";
import { Stat, StatRow } from "@/components/layout/Stat";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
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
import {
  filteredLabels,
  formatDay,
  formatWhen,
  metricStageLabels,
  piiLabels,
  stageLabels,
  statusLabels,
  statusVariant,
} from "@/features/imports/labels";
import { RemoveImport } from "@/features/deletion/RemoveImport";
import { isFinal, useImport, useImportErrors } from "@/features/imports/queries";
import { importStages } from "@/features/imports/stages";
import { useImportScopes } from "@/features/insights/queries";
import { issueLabels } from "@/features/sources/fields";
import { useActiveWorkspace } from "@/features/workspaces/active";
import { NoWorkspace } from "@/features/workspaces/NoWorkspace";
import { ApiError } from "@/lib/api/client";
import type { ImportOut, ImportReport } from "@/lib/api/types";

const isNotFound = (error: unknown) => error instanceof ApiError && error.status === 404;

function Progress({ item }: { item: ImportOut }) {
  const total = item.progress?.total ?? 0;
  const done = item.progress?.processed ?? 0;
  const percent = total > 0 ? Math.round((done / total) * 100) : 0;
  return (
    <section aria-label="Progress" className="rounded-xl border bg-card px-6 py-5">
      <p className="text-body font-medium">
        {item.status === "queued"
          ? "Waiting for the worker to start…"
          : "Reading and storing rows…"}
      </p>
      <div
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        className="mt-3 h-2 overflow-hidden rounded-full bg-muted"
      >
        <div
          className="h-full rounded-full bg-accent transition-[width] duration-500"
          style={{ width: `${String(percent)}%` }}
        />
      </div>
      <p className="tabular mt-2 text-small text-muted-foreground">
        {total > 0 ? `${done.toLocaleString()} of ${total.toLocaleString()} rows` : "Starting"}
      </p>
      {item.retry_at && (
        <p className="mt-3 text-small" role="status">
          Attempt {item.attempt ?? 1} of {item.max_attempts ?? 3} stopped. It will try again at{" "}
          {formatWhen(item.retry_at)} and continue from the last stored batch.
        </p>
      )}
      {importStages(item).length > 0 && (
        <div className="mt-4">
          <PipelineStages
            stages={importStages(item)}
            label="Import stages"
            note="Rows go through every stage in batches of 500; times are the total so far."
          />
        </div>
      )}
    </section>
  );
}

/** DR-40 identity, in the report's own terms (D06 §10.1). */
function Reconciliation({ report }: { report: ImportReport }) {
  if (report.kept_existing !== undefined) return <MetricReconciliation report={report} />;
  const filtered = Object.entries(report.filtered).filter(([, n]) => n > 0);
  const filteredTotal = Object.values(report.filtered).reduce((a, b) => a + b, 0);
  const pii = Object.entries(report.pii_masked).filter(([, n]) => n > 0);
  const dated = Boolean(report.date_range.from ?? report.date_range.to);
  return (
    <Panel aria-labelledby="report-heading">
      <PanelHeader
        id="report-heading"
        title="Import report"
        actions={
          report.reconciled ? (
            <span className="flex items-center gap-1.5 text-small font-medium text-success">
              <CheckCircle2 className="size-4" aria-hidden /> Every row is accounted for
            </span>
          ) : (
            <span className="flex items-center gap-1.5 text-small font-medium text-destructive">
              <XCircle className="size-4" aria-hidden /> Counts do not add up
            </span>
          )
        }
      />
      <div className="space-y-6 px-6 py-5">
        <div className="space-y-2">
          <StatRow>
            <Stat label="Received" value={report.received.toLocaleString()} />
            <Stat
              label="Imported"
              value={report.imported.toLocaleString()}
              tone={report.imported > 0 ? "success" : "default"}
            />
            <Stat
              label="Rejected"
              value={report.rejected.toLocaleString()}
              tone={report.rejected > 0 ? "destructive" : "default"}
            />
            <Stat label="Duplicates" value={report.duplicates.toLocaleString()} />
            <Stat label="Filtered" value={filteredTotal.toLocaleString()} />
            <Stat
              label="Failed"
              value={report.failed.toLocaleString()}
              tone={report.failed > 0 ? "destructive" : "default"}
            />
          </StatRow>
          <p className="tabular text-small text-muted-foreground">
            {report.received.toLocaleString()} received = {report.imported.toLocaleString()}{" "}
            imported + {report.rejected.toLocaleString()} rejected +{" "}
            {report.duplicates.toLocaleString()} duplicates + {filteredTotal.toLocaleString()}{" "}
            filtered + {report.failed.toLocaleString()} failed
          </p>
        </div>
        <div className="grid gap-6 sm:grid-cols-3">
          <FactList
            title="Filtered out"
            empty="Nothing was filtered out."
            items={filtered.map(
              ([reason, n]) => `${filteredLabels[reason] ?? reason}: ${n.toLocaleString()}`,
            )}
          />
          <FactList
            title="Personal data masked"
            empty="No personal data was found."
            items={pii.map(([type, n]) => `${piiLabels[type] ?? type}: ${n.toLocaleString()}`)}
          />
          <FactList
            title="Kept with a note"
            empty="No notes."
            items={Object.entries(report.flags).map(
              ([code, n]) => `${issueLabels[code] ?? code}: ${n.toLocaleString()}`,
            )}
          />
        </div>
        {(dated || report.not_checked.length > 0) && (
          <div className="space-y-1 border-t pt-4 text-small text-muted-foreground">
            {dated && (
              <p>
                Feedback dated {report.date_range.from ? formatDay(report.date_range.from) : "?"} to{" "}
                {report.date_range.to ? formatDay(report.date_range.to) : "?"}
              </p>
            )}
            {report.not_checked.length > 0 && (
              <p>Not checked in this version: {report.not_checked.join(" and ")}.</p>
            )}
          </div>
        )}
      </div>
    </Panel>
  );
}

/** A metric import (IMP-73): rows are observations, and a row that repeated a stored value
 * the person chose to keep is counted as kept, not imported. */
function MetricReconciliation({ report }: { report: ImportReport }) {
  const kept = report.kept_existing ?? 0;
  const replaced = report.replaced ?? 0;
  const dated = Boolean(report.date_range.from ?? report.date_range.to);
  return (
    <Panel aria-labelledby="report-heading">
      <PanelHeader
        id="report-heading"
        title="Import report"
        actions={
          report.reconciled ? (
            <span className="flex items-center gap-1.5 text-small font-medium text-success">
              <CheckCircle2 className="size-4" aria-hidden /> Every row is accounted for
            </span>
          ) : (
            <span className="flex items-center gap-1.5 text-small font-medium text-destructive">
              <XCircle className="size-4" aria-hidden /> Counts do not add up
            </span>
          )
        }
      />
      <div className="space-y-4 px-6 py-5">
        <StatRow>
          <Stat label="Received" value={report.received.toLocaleString()} />
          <Stat
            label="Imported"
            value={report.imported.toLocaleString()}
            tone={report.imported > 0 ? "success" : "default"}
          />
          <Stat
            label="Rejected"
            value={report.rejected.toLocaleString()}
            tone={report.rejected > 0 ? "destructive" : "default"}
          />
          <Stat label="Kept stored value" value={kept.toLocaleString()} />
          <Stat label="Metrics" value={(report.metrics ?? 0).toLocaleString()} />
        </StatRow>
        <p className="tabular text-small text-muted-foreground">
          {report.received.toLocaleString()} received = {report.imported.toLocaleString()} imported
          + {report.rejected.toLocaleString()} rejected + {kept.toLocaleString()} kept stored value
          {replaced > 0 && (
            <>. {replaced.toLocaleString()} of the imported rows replaced a stored value.</>
          )}
        </p>
        {dated && (
          <p className="border-t pt-4 text-small text-muted-foreground">
            Values dated {report.date_range.from ? formatDay(report.date_range.from) : "?"} to{" "}
            {report.date_range.to ? formatDay(report.date_range.to) : "?"}.{" "}
            <Link
              to="/metrics"
              className="font-medium text-accent-text underline-offset-4 hover:underline"
            >
              Open Metrics
            </Link>
          </p>
        )}
      </div>
    </Panel>
  );
}

function FactList({ title, empty, items }: { title: string; empty: string; items: string[] }) {
  return (
    <div>
      <h3 className="text-caption font-medium text-muted-foreground">{title}</h3>
      {items.length === 0 ? (
        <p className="mt-1 text-small text-muted-foreground">{empty}</p>
      ) : (
        <ul className="mt-1 space-y-0.5 text-small">
          {items.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function RowErrors({ ws, id, report }: { ws: string; id: string; report: ImportReport | null }) {
  const isMetrics = report?.kept_existing !== undefined;
  // Duplicates and filtered rows are not errors, but they did not make it through either.
  const setAside = report
    ? report.duplicates + Object.values(report.filtered).reduce((a, b) => a + b, 0)
    : 0;
  const allClear =
    setAside === 0
      ? "Every row made it through."
      : `${setAside.toLocaleString()} ${setAside === 1 ? "row was" : "rows were"} set aside as duplicates or filtered; the report above counts them.`;
  const [kind, setKind] = useState("");
  const [stage, setStage] = useState("");
  const errors = useImportErrors(ws, id, { kind, stage }, true);
  const kindId = useId();
  const stageId = useId();
  return (
    <Panel aria-labelledby="errors-heading">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b px-6 py-3">
        <h2 id="errors-heading" className="text-heading font-semibold">
          Rejected and failed rows
        </h2>
        <div className="flex flex-wrap gap-3">
          <div className="flex items-center gap-2">
            <label htmlFor={kindId} className="text-small text-muted-foreground">
              Kind
            </label>
            <NativeSelect
              id={kindId}
              className="h-8 w-32"
              value={kind}
              onChange={(e) => {
                setKind(e.target.value);
              }}
            >
              <option value="">All</option>
              <option value="rejected">Rejected</option>
              <option value="failed">Failed</option>
            </NativeSelect>
          </div>
          <div className="flex items-center gap-2">
            <label htmlFor={stageId} className="text-small text-muted-foreground">
              Stage
            </label>
            <NativeSelect
              id={stageId}
              className="h-8 w-48"
              value={stage}
              onChange={(e) => {
                setStage(e.target.value);
              }}
            >
              <option value="">All</option>
              {Object.entries(isMetrics ? metricStageLabels : stageLabels).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </NativeSelect>
          </div>
        </div>
      </div>
      <div className="px-6 py-3">
        {errors.isPending && <Skeleton className="my-2 h-8 w-full" />}
        {errors.isError && <ErrorAlert error={errors.error} title="Rows could not load" />}
        {errors.isSuccess && errors.data.items.length === 0 && (
          <EmptyState
            compact
            icon={CheckCircle2}
            title="No rejected or failed rows"
            description={kind || stage ? "Nothing matches these filters." : allClear}
          />
        )}
        {errors.isSuccess && errors.data.items.length > 0 && (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Row</TableHead>
                <TableHead>Kind</TableHead>
                <TableHead>Stage</TableHead>
                <TableHead>Reason</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {errors.data.items.map((e) => (
                <TableRow key={e.id}>
                  <TableCell className="tabular">{e.row_number}</TableCell>
                  <TableCell>{e.kind === "rejected" ? "Rejected" : "Failed"}</TableCell>
                  <TableCell>{stageLabels[e.stage] ?? e.stage}</TableCell>
                  <TableCell>{issueLabels[e.code] ?? e.message}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
        {errors.isSuccess && errors.data.next_cursor && (
          <p className="pt-3 text-caption text-muted-foreground">Showing the first 200 rows.</p>
        )}
      </div>
    </Panel>
  );
}

/** Where this import's records stand in the latest analysis, with links to its views (IMP-83). */
function InAnalysis({ ws, id }: { ws: string; id: string }) {
  const scopes = useImportScopes(ws);
  if (scopes.isPending) return <Skeleton className="h-24 w-full" aria-label="Loading analysis" />;
  if (scopes.isError) return null;
  const records = scopes.data.find((s) => s.id === id)?.records ?? 0;
  const views = [
    { to: "/insights", label: "Insights" },
    { to: "/requests", label: "Requests" },
    { to: "/priorities", label: "Priorities" },
  ];
  return (
    <Panel aria-labelledby="in-analysis-heading">
      <PanelHeader
        id="in-analysis-heading"
        title="In the analysis"
        description={
          records > 0
            ? `${records.toLocaleString()} record${records === 1 ? "" : "s"} of this import are in the latest analysis. Open a view limited to them.`
            : "This import is not in the latest analysis yet. Run the analysis from the dashboard to include it."
        }
      />
      {records > 0 && (
        <div className="flex flex-wrap gap-2 px-6 py-4">
          {views.map((v) => (
            <Button key={v.to} variant="outline" size="sm" asChild>
              <Link to={`${v.to}?import=${id}`}>
                {v.label} for this import
                <ArrowRight aria-hidden />
              </Link>
            </Button>
          ))}
        </div>
      )}
    </Panel>
  );
}

/** Import report and progress (UI-04): status while running, then the reconciliation. */
export function ImportDetailPage() {
  const { importId } = useParams();
  const { active } = useActiveWorkspace();
  const ws = active?.workspace_id;
  const item = useImport(ws, importId);

  if (!active) return <NoWorkspace />;
  const back = (
    <Button variant="outline" asChild>
      <Link to="/imports">
        <ArrowLeft aria-hidden />
        Back to imports
      </Link>
    </Button>
  );

  if (item.isPending) {
    return (
      <div className="space-y-4" aria-label="Loading import">
        <Skeleton className="h-10 w-72" />
        <Skeleton className="h-32 w-full" />
      </div>
    );
  }
  if (item.isError && item.data?.removing && isNotFound(item.error)) {
    return (
      <>
        <PageHeader title={item.data.original_filename ?? "Import"} actions={back} />
        <Alert>
          <CheckCircle2 aria-hidden />
          <AlertTitle>This import was removed</AlertTitle>
          <AlertDescription>
            Its records and uploaded file were permanently deleted. The audit log keeps who removed
            it and when.
          </AlertDescription>
        </Alert>
      </>
    );
  }
  if (item.isError) {
    return (
      <>
        <PageHeader title="Import" actions={back} />
        <ErrorAlert error={item.error} title="This import could not load" />
      </>
    );
  }
  const data = item.data;
  const isMetrics = data.source_type === "metrics";
  const done = data.status === "completed" || data.status === "completed_with_errors";
  return (
    <>
      <PageHeader
        title={data.original_filename ?? "Import"}
        meta={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <Badge variant={statusVariant[data.status]}>{statusLabels[data.status]}</Badge>
            <span>Started {formatWhen(data.created_at)}</span>
          </span>
        }
        actions={
          <>
            {back}
            {done && (
              <Button asChild>
                <Link to={isMetrics ? "/metrics" : "/"}>
                  {isMetrics ? "Open Metrics" : "Analyse on the dashboard"}
                  <ArrowRight aria-hidden />
                </Link>
              </Button>
            )}
          </>
        }
      />
      <div className="space-y-6">
        {data.removing && (
          <Alert>
            <Loader2 className="animate-spin" aria-hidden />
            <AlertTitle>Removing this import…</AlertTitle>
            <AlertDescription>
              Its records are being deleted everywhere they were used. This page updates when it
              finishes.
            </AlertDescription>
          </Alert>
        )}
        {!isFinal(data.status) && <Progress item={data} />}
        {data.status === "failed" && (
          <Alert variant="destructive">
            <XCircle aria-hidden />
            <AlertTitle>The import failed</AlertTitle>
            <AlertDescription>
              {data.error ?? "The import stopped before it finished."}
            </AlertDescription>
          </Alert>
        )}
        {data.report && "received" in data.report && <Reconciliation report={data.report} />}
        {done && !isMetrics && ws && importId && <InAnalysis ws={ws} id={importId} />}
        {isFinal(data.status) && importStages(data).length > 0 && (
          <Panel aria-labelledby="stages-heading">
            <PanelHeader
              id="stages-heading"
              title="Stages"
              description="What each stage did with this file and how long it took."
            />
            <div className="px-6 py-4">
              <PipelineStages stages={importStages(data)} label="Import stages" />
            </div>
          </Panel>
        )}
        {isFinal(data.status) && ws && importId && (
          <RowErrors ws={ws} id={importId} report={data.report} />
        )}
        {isFinal(data.status) && !data.removing && active.role === "owner" && ws && importId && (
          <RemoveImport ws={ws} importId={importId} />
        )}
      </div>
    </>
  );
}
