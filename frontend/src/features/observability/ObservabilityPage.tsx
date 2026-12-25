import { RefreshCw } from "lucide-react";
import { type ReactNode, useId } from "react";
import { Link, useSearchParams } from "react-router";

import { EmptyState } from "@/components/layout/EmptyState";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { PageHeader } from "@/components/layout/PageHeader";
import { Panel, PanelBody, PanelHeader } from "@/components/layout/Panel";
import { Stat, StatRow } from "@/components/layout/Stat";
import { formatSeconds } from "@/components/pipeline/format";
import { PipelineStages } from "@/components/pipeline/PipelineStages";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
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
import { runSeconds, runStageLabels, runStages } from "@/features/analysis/stages";
import { LineagePanel } from "@/features/observability/LineagePanel";
import { LogsPanel } from "@/features/observability/LogsPanel";
import { useObservability } from "@/features/observability/queries";
import { checkLabel } from "@/features/system/status";
import { useActiveWorkspace } from "@/features/workspaces/active";
import { NoWorkspace } from "@/features/workspaces/NoWorkspace";
import { SettingsTabs } from "@/features/workspaces/SettingsTabs";
import type {
  CheckOut,
  JobErrorOut,
  ModelLatencyOut,
  ObservabilityOut,
  ObservabilityWindow,
  RunOut,
} from "@/lib/api/types";

const windows: Record<ObservabilityWindow, string> = {
  "24h": "Last 24 hours",
  "7d": "Last 7 days",
  "30d": "Last 30 days",
};
const services: [string, string][] = [
  ["database", "Database"],
  ["model_runtime", "AI runtime"],
  ["worker", "Background worker"],
];
const jobTypes: Record<string, string> = {
  ingest: "Import",
  analysis: "Analysis",
  generate_document: "PRD or report",
  suggest_milestones: "Milestones",
  reembed: "Re-embed",
  reprocess: "Reprocess",
};
const runStatus: Record<string, "success" | "warning" | "destructive" | "secondary"> = {
  succeeded: "success",
  succeeded_with_errors: "warning",
  failed: "destructive",
  cancelled: "secondary",
};

const ms = (value: number | null) => (value === null ? "–" : `${value.toLocaleString()} ms`);
const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

function HealthRow({ data }: { data: ObservabilityOut }) {
  const waitHint =
    data.queue.oldest_wait_seconds !== null
      ? `oldest waiting ${formatSeconds(data.queue.oldest_wait_seconds)}`
      : "nothing waiting";
  return (
    <StatRow>
      {services.map(([key, name]) => {
        const check: CheckOut | undefined = data.health[key];
        const label = check ? checkLabel[check.status].label : "Unknown";
        return (
          <Stat
            key={key}
            label={name}
            value={label}
            word
            tone={check?.status === "ok" ? "success" : "destructive"}
            hint={check?.detail ?? (check?.latency_ms != null ? `${check.latency_ms} ms` : null)}
          />
        );
      })}
      <Stat
        label="Queue"
        value={`${data.queue.waiting.toLocaleString()} waiting`}
        word
        tone={
          data.queue.oldest_wait_seconds && data.queue.oldest_wait_seconds > 60
            ? "attention"
            : "default"
        }
        hint={`${data.queue.running.toLocaleString()} running, ${waitHint}`}
      />
    </StatRow>
  );
}

function slowest(run: RunOut): string | null {
  const stages = runStages(run).filter((s) => s.seconds !== null);
  if (stages.length === 0) return null;
  const top = stages.reduce((a, b) => ((b.seconds ?? 0) > (a.seconds ?? 0) ? b : a));
  return `${runStageLabels[top.key]?.split(":")[0] ?? top.key}, ${formatSeconds(top.seconds ?? 0)}`;
}

function RunsPanel({ runs }: { runs: RunOut[] }) {
  return (
    <Panel aria-labelledby="obs-runs">
      <PanelHeader
        id="obs-runs"
        title="Analysis runs"
        description="The latest runs, newest first. Open a run for each stage's time and counts."
      />
      {runs.length === 0 ? (
        <PanelBody>
          <EmptyState
            compact
            title="No analysis runs yet"
            description="Runs appear here once the analysis has run."
          />
        </PanelBody>
      ) : (
        <ul className="divide-y">
          {runs.map((run) => {
            const seconds = runSeconds(run);
            const stages = runStages(run);
            return (
              <li key={run.id} className="px-6 py-4">
                <details>
                  <summary className="flex cursor-pointer flex-wrap items-center gap-x-4 gap-y-1">
                    <span className="font-medium">{when(run.created_at)}</span>
                    <Badge variant={runStatus[run.status] ?? "outline"}>
                      {run.status.replaceAll("_", " ")}
                    </Badge>
                    {run.is_current && <Badge variant="outline">Current</Badge>}
                    <span className="text-small text-ink-3">
                      {seconds !== null ? formatSeconds(seconds) : "not finished"}
                      {slowest(run) && ` · slowest: ${slowest(run) ?? ""}`}
                      {run.tokens &&
                        ` · ${(run.tokens.prompt_tokens + run.tokens.output_tokens).toLocaleString()} tokens`}
                    </span>
                  </summary>
                  <div className="mt-3 space-y-2">
                    {run.error && <p className="text-small text-destructive">{run.error}</p>}
                    {stages.length > 0 ? (
                      <PipelineStages
                        stages={stages}
                        label={`Stages of the run of ${when(run.created_at)}`}
                      />
                    ) : (
                      <p className="text-small text-ink-3">
                        This run was made before stage times were recorded.
                      </p>
                    )}
                  </div>
                </details>
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}

function ErrorsPanel({ errors, period }: { errors: JobErrorOut[]; period: string }) {
  return (
    <Panel aria-labelledby="obs-errors">
      <PanelHeader
        id="obs-errors"
        title="Errors"
        description="Jobs that failed or are waiting to retry. The worker records the error type only, never data."
      />
      {errors.length === 0 ? (
        <PanelBody>
          <EmptyState
            compact
            title="No failed jobs"
            description={`Nothing failed in the ${period.toLowerCase()}.`}
          />
        </PanelBody>
      ) : (
        <div className="overflow-x-auto">
          <Table aria-label="Failed and retrying jobs">
            <TableHeader>
              <TableRow>
                <TableHead>When</TableHead>
                <TableHead>Job</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Error</TableHead>
                <TableHead className="text-right">Attempts</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {errors.map((e) => (
                <TableRow key={e.job_id}>
                  <TableCell className="whitespace-nowrap">{when(e.at)}</TableCell>
                  <TableCell>
                    {e.import_id ? (
                      <Link
                        className="text-accent-text underline-offset-2 hover:underline"
                        to={`/imports/${e.import_id}`}
                      >
                        {jobTypes[e.job_type] ?? e.job_type}
                      </Link>
                    ) : (
                      (jobTypes[e.job_type] ?? e.job_type)
                    )}
                    {e.stage && (
                      <span className="text-ink-3">
                        {" "}
                        · {runStageLabels[e.stage]?.split(":")[0] ?? e.stage}
                      </span>
                    )}
                  </TableCell>
                  <TableCell>
                    <Badge variant={e.status === "failed" ? "destructive" : "warning"}>
                      {e.status === "failed" ? "Failed" : "Retrying"}
                    </Badge>
                  </TableCell>
                  <TableCell className="min-w-48">
                    {e.stage_error ?? e.error ?? (
                      <span className="text-ink-3">Ended by the job; no error type recorded</span>
                    )}
                    {e.stage_error && e.error && (
                      <span className="block text-small text-ink-3">{e.error}</span>
                    )}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {e.attempts} of {e.max_attempts}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </Panel>
  );
}

function ModelsPanel({ models, period }: { models: ModelLatencyOut[]; period: string }) {
  return (
    <Panel aria-labelledby="obs-models">
      <PanelHeader
        id="obs-models"
        title="Model latency"
        description="Every model call of this workspace, with the model server's own timings and token counts."
      />
      {models.length === 0 ? (
        <PanelBody>
          <EmptyState
            compact
            title="No model calls"
            description={`No model was called in the ${period.toLowerCase()}.`}
          />
        </PanelBody>
      ) : (
        <div className="overflow-x-auto">
          <Table aria-label="Model latency by call">
            <TableHeader>
              <TableRow>
                <TableHead>Call</TableHead>
                <TableHead>Model</TableHead>
                <TableHead className="text-right">Calls</TableHead>
                <TableHead className="text-right">Failed</TableHead>
                <TableHead className="text-right">Median</TableHead>
                <TableHead className="text-right">95th percentile</TableHead>
                <TableHead className="text-right">Slowest</TableHead>
                <TableHead className="text-right">Tokens in / out</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {models.map((m) => (
                <TableRow key={`${m.call_id}-${m.model_tag}-${m.provider}`}>
                  <TableCell className="font-medium">{m.call_id}</TableCell>
                  <TableCell>
                    {m.model_tag}
                    {m.provider !== "ollama" && <span className="text-ink-3"> ({m.provider})</span>}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {m.calls.toLocaleString()}
                  </TableCell>
                  <TableCell
                    className={
                      m.failed
                        ? "text-right text-destructive tabular-nums"
                        : "text-right tabular-nums"
                    }
                  >
                    {m.failed.toLocaleString()}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{ms(m.p50_ms)}</TableCell>
                  <TableCell className="text-right tabular-nums">{ms(m.p95_ms)}</TableCell>
                  <TableCell className="text-right tabular-nums">{ms(m.max_ms)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">
                    {m.prompt_tokens.toLocaleString()} / {m.output_tokens.toLocaleString()}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </Panel>
  );
}

/** The overview, then ``below`` once the overview has answered: its height depends on the data,
 * so panels shown under it earlier would jump down when it arrives. */
function Overview({ ws, below }: { ws: string; below: ReactNode }) {
  const [params, setParams] = useSearchParams();
  const raw = params.get("window");
  const window: ObservabilityWindow = raw === "24h" || raw === "30d" ? raw : "7d";
  const overview = useObservability(ws, window);
  const selectId = useId();
  const period = windows[window];
  const counts = overview.data?.job_counts ?? {};
  const finished = Object.values(counts).reduce((a, b) => a + b, 0);

  return (
    <>
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div className="space-y-1.5">
          <Label htmlFor={selectId}>Period</Label>
          <NativeSelect
            id={selectId}
            className="h-9 w-auto"
            value={window}
            onChange={(e) => {
              const next = new URLSearchParams(params);
              next.set("window", e.target.value);
              setParams(next, { replace: true });
            }}
          >
            {Object.entries(windows).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </NativeSelect>
        </div>
        <Button
          variant="outline"
          size="sm"
          onClick={() => void overview.refetch()}
          disabled={overview.isFetching}
        >
          <RefreshCw className={overview.isFetching ? "animate-spin" : undefined} aria-hidden />
          Refresh
        </Button>
      </div>
      {overview.isPending && (
        <div className="space-y-4" aria-label="Loading observability">
          <Skeleton className="h-28 w-full" />
          <Skeleton className="h-48 w-full" />
        </div>
      )}
      {overview.isError && (
        <ErrorAlert
          error={overview.error}
          title="Observability could not load"
          onRetry={() => void overview.refetch()}
        />
      )}
      {overview.data && (
        <div className="space-y-6">
          <HealthRow data={overview.data} />
          <p className="text-small text-ink-3">
            {period}: {finished.toLocaleString()} jobs finished
            {counts["failed"] ? `, ${counts["failed"].toLocaleString()} failed` : ", none failed"}.
            Checked {new Date(overview.data.checked_at).toLocaleTimeString()}; refreshes every 15
            seconds.
          </p>
          <RunsPanel runs={overview.data.runs} />
          <ErrorsPanel errors={overview.data.errors} period={period} />
          <ModelsPanel models={overview.data.models} period={period} />
        </div>
      )}
      {!overview.isPending && below}
    </>
  );
}

/** Settings › Observability (IMP-85): for Owners, what ran, how long it took, what failed,
 * recent log lines and where a record came from. */
export function ObservabilityPage() {
  const { active } = useActiveWorkspace();
  if (!active) return <NoWorkspace />;
  const isOwner = active.role === "owner";
  return (
    <div className="max-w-6xl">
      <PageHeader
        title="Observability"
        description={`Runs, errors, queue, model latency, logs and record lineage for ${active.workspace_name}.`}
      />
      <SettingsTabs />
      {isOwner ? (
        <div className="space-y-6">
          <Overview
            ws={active.workspace_id}
            below={
              <>
                <LogsPanel ws={active.workspace_id} />
                <LineagePanel ws={active.workspace_id} />
              </>
            }
          />
        </div>
      ) : (
        <EmptyState
          title="Owners only"
          description="Observability shows system details of this workspace; ask an Owner if you need them."
        />
      )}
    </div>
  );
}
