import { ChevronRight, Sparkles } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";

import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { formatSeconds } from "@/components/pipeline/format";
import { PipelineStages } from "@/components/pipeline/PipelineStages";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  categoryLabels,
  formatRemaining,
  isActive,
  stepLabels,
  stepOrder,
  useAnalysisStatus,
  useStartAnalysis,
} from "@/features/analysis/queries";
import { TokenUsageList } from "@/components/usage/TokenUsageList";
import { runSeconds, runStages, tokenStageLabels } from "@/features/analysis/stages";
import { formatWhen } from "@/features/imports/labels";
import type { MembershipOut, RunOut } from "@/lib/api/types";
import { cn } from "@/lib/utils";

/** What a counted step counts. */
const stepUnits: Record<string, string> = {
  embed: "records",
  classify: "records",
  name: "themes",
  requests: "feature requests",
};

/** Which of the fixed analysis steps is running (IMP-32), how far it is, and, once the rate
 * so far can be trusted, the time it has left. Polled every 2 s while a run is active. */
function StepProgress({ run }: { run: RunOut }) {
  const index = run.step ? (stepOrder as readonly string[]).indexOf(run.step) : -1;
  const label = run.step ? (stepLabels[run.step] ?? run.step) : "Waiting for the worker to start";
  const { done, total } = run.progress ?? {};
  const counted = typeof done === "number" && typeof total === "number" && total > 0;
  const share = counted ? Math.min(1, done / total) : 0;
  const unit = (run.step && stepUnits[run.step]) ?? "items";
  const remaining = run.remaining_seconds;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2 text-small">
        <span className="font-medium" role="status">
          {label}
        </span>
        {index >= 0 && (
          <span className="tabular text-muted-foreground">
            Step {index + 1} of {stepOrder.length}
          </span>
        )}
      </div>
      <div className="flex gap-1" aria-hidden>
        {stepOrder.map((step, i) =>
          i === index && counted ? (
            <span key={step} className="relative h-1 flex-1 overflow-hidden rounded-full bg-muted">
              <span
                className="absolute inset-y-0 left-0 rounded-full bg-accent transition-[width] duration-500"
                style={{ width: `${String(share * 100)}%` }}
              />
            </span>
          ) : (
            <span
              key={step}
              className={cn(
                "h-1 flex-1 rounded-full bg-muted transition-colors duration-300",
                i < index && "bg-accent",
                i === index && "animate-pulse bg-accent/60",
              )}
            />
          ),
        )}
      </div>
      {counted && (
        <p className="tabular text-small text-muted-foreground">
          <span
            role="progressbar"
            aria-label={`${label}: ${unit} done`}
            aria-valuemin={0}
            aria-valuemax={total}
            aria-valuenow={done}
          >
            {done.toLocaleString()} of {total.toLocaleString()} {unit}
          </span>
          {done >= total ? (
            <> · finishing this step</>
          ) : (
            typeof remaining === "number" && <> · {formatRemaining(remaining)}</>
          )}
        </p>
      )}
    </div>
  );
}

/** The run's stages while it runs (IMP-80), with the retry state and the step's estimate.
 * Runs that have not reached the worker yet show the plain step line instead. */
function RunProgress({ run }: { run: RunOut }) {
  const stages = runStages(run);
  if (stages.length === 0) return <StepProgress run={run} />;
  const remaining = run.remaining_seconds;
  return (
    <div className="space-y-2">
      {run.retry_at && (
        <Alert>
          <AlertTitle>
            Attempt {run.attempt ?? 1} of {run.max_attempts ?? 3} stopped
          </AlertTitle>
          <AlertDescription>
            The run will try again at {formatWhen(run.retry_at)} and continue from the stage it was
            in. Nothing is lost.
          </AlertDescription>
        </Alert>
      )}
      <PipelineStages stages={stages} label="Analysis stages" />
      {typeof remaining === "number" && (
        <p className="tabular text-small text-muted-foreground" role="status">
          {formatRemaining(remaining)}
        </p>
      )}
    </div>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-caption text-muted-foreground">{label}</dt>
      <dd className="tabular text-body font-medium">{value}</dd>
    </div>
  );
}

/**
 * Analysis (UI-05 subset): one compact bar to run an analysis, follow its steps and open the
 * last run's report. The findings themselves are on the Insights page. With a `title` it is
 * the head of its page: the title, the analysis it shows and the page's actions, no card.
 */
export function AnalysisPanel({
  membership,
  title,
  actions,
}: {
  membership: MembershipOut;
  title?: string;
  actions?: ReactNode;
}) {
  const ws = membership.workspace_id;
  const status = useAnalysisStatus(ws);
  const start = useStartAnalysis(ws);
  const canRun = membership.role === "editor" || membership.role === "owner";

  if (status.isPending) {
    return <Skeleton className="h-[74px] w-full rounded-xl" aria-label="Loading analysis status" />;
  }
  if (status.isError) {
    return (
      <ErrorAlert
        error={status.error}
        title="Analysis status could not load"
        onRetry={() => void status.refetch()}
      />
    );
  }
  const { analysable_records: records, records_since_last_run: since } = status.data;
  const latest = status.data.latest_run;
  const current = status.data.current_run;
  const running = isActive(latest);
  const report = current?.report;
  const summary =
    records === 0
      ? "No analysable records; import data first."
      : `${records.toLocaleString()} analysable records · ${since.toLocaleString()} added since the last run`;

  return (
    <section
      aria-labelledby="analysis-heading"
      className={cn(!title && "rounded-xl border bg-card px-5 py-4")}
    >
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
        {!title && (
          <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-accent-soft text-accent-text">
            <Sparkles className="size-4" aria-hidden />
          </span>
        )}
        <div className="min-w-0 flex-1 basis-64">
          {title && (
            <h1 className="mb-1 heading-gradient text-page font-semibold tracking-[-0.02em]">
              {title}
            </h1>
          )}
          <h2
            id="analysis-heading"
            className={cn("text-body", title ? "text-ink-2" : "font-semibold")}
          >
            {current?.finished_at ? `Analysis of ${formatWhen(current.finished_at)}` : "Analysis"}
          </h2>
          <p className="text-small text-muted-foreground">{summary}</p>
        </div>
        {actions}
        {records === 0 ? (
          <Button asChild variant="outline" size="sm">
            <Link to="/imports">Import feedback</Link>
          </Button>
        ) : (
          canRun && (
            <div className="flex flex-wrap items-center gap-2">
              {current && !running && (
                <Button
                  variant="ghost"
                  onClick={() => {
                    start.mutate("full");
                  }}
                  disabled={start.isPending}
                  title="Ask the model again about every record, instead of reusing the labels of records already analysed"
                >
                  Full re-analysis
                </Button>
              )}
              <Button
                variant={current && !title ? "outline" : "default"}
                onClick={() => {
                  start.mutate("incremental");
                }}
                disabled={running || start.isPending}
              >
                {running ? "Analysis running…" : current ? "Run again" : "Run analysis"}
              </Button>
            </div>
          )
        )}
      </div>

      {(start.isError || running || latest?.status === "failed") && (
        <div className="mt-4 space-y-3 border-t pt-4">
          {start.isError && (
            <ErrorAlert
              error={start.error}
              title="The run could not start"
              hint="Check System status, then try again."
            />
          )}
          {running && latest && <RunProgress run={latest} />}
          {latest?.status === "failed" && (
            <>
              <Alert variant="destructive">
                <AlertTitle>The last run failed</AlertTitle>
                <AlertDescription>
                  {latest.error ?? "The run stopped before it finished."} Previous results are still
                  shown.
                </AlertDescription>
              </Alert>
              {runStages(latest).length > 0 && (
                <PipelineStages stages={runStages(latest)} label="Stages of the failed run" />
              )}
            </>
          )}
        </div>
      )}

      {!report && !running && records > 0 && (
        <p className="mt-3 text-small text-muted-foreground">
          No analysis has run yet in this workspace.
        </p>
      )}

      {report?.deleted_records ? (
        <p className="mt-3 text-small text-ink-2" role="note">
          {report.deleted_records.toLocaleString()}{" "}
          {report.deleted_records === 1 ? "record" : "records"} deleted since this analysis; run it
          again to regroup.
        </p>
      ) : null}

      {report && (
        <details className="group mt-3">
          <summary className="inline-flex cursor-pointer list-none items-center gap-1 rounded text-small font-medium text-muted-foreground hover:text-foreground [&::-webkit-details-marker]:hidden">
            <ChevronRight
              className="size-4 transition-transform duration-150 group-open:rotate-90"
              aria-hidden
            />
            Run details
          </summary>
          <div className="mt-3 space-y-4 rounded-xl border bg-surface-2 px-5 py-4">
            <dl className="flex flex-wrap gap-x-10 gap-y-3">
              <Fact label="Records analysed" value={report.embedded.toLocaleString()} />
              {report.themes !== undefined && (
                <Fact label="Themes found" value={report.themes.toLocaleString()} />
              )}
              {report.requests !== undefined && (
                <Fact label="Request groups" value={report.requests.toLocaleString()} />
              )}
              {report.by_classifier !== undefined && report.by_classifier > 0 && (
                <Fact
                  label="Labelled by the fast classifier"
                  value={`${report.by_classifier.toLocaleString()} of ${report.classified.toLocaleString()}`}
                />
              )}
              {report.unclassified > 0 && (
                <Fact label="Not labelled" value={report.unclassified.toLocaleString()} />
              )}
              {report.embedding_failed > 0 && (
                <Fact label="Could not be read" value={report.embedding_failed.toLocaleString()} />
              )}
            </dl>
            {runStages(current).length > 0 && (
              <div className="space-y-1.5">
                <h3 className="text-caption font-medium text-muted-foreground">
                  Stages
                  {runSeconds(current) !== null &&
                    ` · ${formatSeconds(runSeconds(current) ?? 0)} in total`}
                </h3>
                <PipelineStages stages={runStages(current)} label="Stages of this run" />
              </div>
            )}
            {current.tokens && <TokenUsageList usage={current.tokens} labels={tokenStageLabels} />}
            {report.categories && Object.keys(report.categories).length > 0 && (
              <div>
                <h3 className="text-caption font-medium text-muted-foreground">Feedback by type</h3>
                <ul className="mt-1 flex flex-wrap gap-x-6 gap-y-1 text-small">
                  {Object.entries(report.categories)
                    .sort(([, a], [, b]) => b - a)
                    .map(([category, n]) => (
                      <li key={category}>
                        {categoryLabels[category] ?? category}:{" "}
                        <span className="tabular font-medium">{n.toLocaleString()}</span>
                      </li>
                    ))}
                </ul>
              </div>
            )}
          </div>
        </details>
      )}
    </section>
  );
}
