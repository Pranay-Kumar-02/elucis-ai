import { ChevronRight, Sparkles } from "lucide-react";
import { Link } from "react-router";

import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  categoryLabels,
  isActive,
  stepLabels,
  stepOrder,
  useAnalysisStatus,
  useStartAnalysis,
} from "@/features/analysis/queries";
import { formatWhen } from "@/features/imports/labels";
import type { MembershipOut, RunOut } from "@/lib/api/types";
import { cn } from "@/lib/utils";

function progressText(run: RunOut): string {
  const step = run.step ? (stepLabels[run.step] ?? run.step) : "Waiting for the worker to start";
  const p = run.progress ?? {};
  const done = Object.entries(p).find(([k, v]) => k !== "step" && typeof v === "number");
  return done ? `${step} (${String(done[1])} done)` : step;
}

/** Which of the fixed analysis steps is running, as a determinate indicator (IMP-32). */
function StepProgress({ run }: { run: RunOut }) {
  const index = run.step ? (stepOrder as readonly string[]).indexOf(run.step) : -1;
  return (
    <div className="space-y-2" role="status">
      <div className="flex flex-wrap items-baseline justify-between gap-2 text-small">
        <span className="font-medium">{progressText(run)}</span>
        {index >= 0 && (
          <span className="tabular text-muted-foreground">
            Step {index + 1} of {stepOrder.length}
          </span>
        )}
      </div>
      <div className="flex gap-1" aria-hidden>
        {stepOrder.map((step, i) => (
          <span
            key={step}
            className={cn(
              "h-1 flex-1 rounded-full bg-muted transition-colors duration-300",
              i < index && "bg-primary",
              i === index && "animate-pulse bg-primary/60",
            )}
          />
        ))}
      </div>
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
 * last run's report. The findings themselves are on the Insights page.
 */
export function AnalysisPanel({ membership }: { membership: MembershipOut }) {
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
    <section aria-labelledby="analysis-heading" className="rounded-xl border bg-card px-5 py-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
        <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-lagoon-tint text-lagoon">
          <Sparkles className="size-4" aria-hidden />
        </span>
        <div className="min-w-0 flex-1 basis-64">
          <h2 id="analysis-heading" className="text-body font-semibold">
            {current?.finished_at ? `Analysis of ${formatWhen(current.finished_at)}` : "Analysis"}
          </h2>
          <p className="text-small text-muted-foreground">{summary}</p>
        </div>
        {records === 0 ? (
          <Button asChild variant="outline" size="sm">
            <Link to="/imports">Import feedback</Link>
          </Button>
        ) : (
          canRun && (
            <Button
              variant={current ? "outline" : "default"}
              onClick={() => {
                start.mutate();
              }}
              disabled={running || start.isPending}
            >
              {running ? "Analysis running…" : current ? "Run again" : "Run analysis"}
            </Button>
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
          {running && latest && <StepProgress run={latest} />}
          {latest?.status === "failed" && (
            <Alert variant="destructive">
              <AlertTitle>The last run failed</AlertTitle>
              <AlertDescription>
                {latest.error ?? "The run stopped before it finished."} Previous results are still
                shown.
              </AlertDescription>
            </Alert>
          )}
        </div>
      )}

      {!report && !running && records > 0 && (
        <p className="mt-3 text-small text-muted-foreground">
          No analysis has run yet in this workspace.
        </p>
      )}

      {report && (
        <details className="group mt-3">
          <summary className="inline-flex cursor-pointer list-none items-center gap-1 rounded text-small font-medium text-muted-foreground hover:text-foreground [&::-webkit-details-marker]:hidden">
            <ChevronRight
              className="size-4 transition-transform duration-150 group-open:rotate-90"
              aria-hidden
            />
            Run details
          </summary>
          <div className="mt-3 space-y-4 rounded-lg bg-mist px-4 py-3">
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
