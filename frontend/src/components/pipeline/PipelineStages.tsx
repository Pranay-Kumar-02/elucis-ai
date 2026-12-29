import { AlertTriangle, CheckCircle2, Circle, Loader2, XCircle } from "lucide-react";
import { useEffect, useState } from "react";

import type { StageStatus } from "@/lib/api/types";
import { formatSeconds } from "@/components/pipeline/format";
import { cn } from "@/lib/utils";

/** One row of a pipeline: what the stage did, from real job data only (IMP-80). */
export interface PipelineStage {
  key: string;
  label: string;
  status: StageStatus;
  /** Counts the stage stored, already in words ("1,585 embedded"). */
  facts?: string[];
  /** Measured seconds, when the stage has finished (or a running total for imports). */
  seconds?: number | null;
  /** While running: the stage's first start, so the elapsed time can count up. */
  startedAt?: string | null;
  error?: string | null;
  /** A counted stage's progress while it runs. */
  progress?: { done: number; total: number; unit: string } | null;
}

const statusWords: Record<StageStatus, string> = {
  waiting: "Waiting",
  running: "Running",
  done: "Done",
  retrying: "Stopped, will retry",
  failed: "Failed",
};

/** The current time, updated every second while ``active`` (for a running stage's clock). */
function useNow(active: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return undefined;
    const timer = window.setInterval(() => {
      setNow(Date.now());
    }, 1000);
    return () => {
      window.clearInterval(timer);
    };
  }, [active]);
  return now;
}

function StatusIcon({ status }: { status: StageStatus }) {
  const common = "size-4 shrink-0";
  switch (status) {
    case "done":
      return <CheckCircle2 className={cn(common, "text-success")} aria-hidden />;
    case "running":
      return (
        <Loader2 className={cn(common, "text-accent-text motion-safe:animate-spin")} aria-hidden />
      );
    case "retrying":
      return <AlertTriangle className={cn(common, "text-warning")} aria-hidden />;
    case "failed":
      return <XCircle className={cn(common, "text-destructive")} aria-hidden />;
    default:
      return <Circle className={cn(common, "text-muted-foreground/60")} aria-hidden />;
  }
}

/**
 * The stages of an import or an analysis run, in order, with each stage's status, what it
 * stored and how long it took. Nothing here is animated beyond the running stage's spinner
 * and clock: every number comes from the job.
 */
export function PipelineStages({
  stages,
  label,
  note,
}: {
  stages: PipelineStage[];
  label: string;
  note?: string;
}) {
  const running = stages.some((s) => s.status === "running");
  const now = useNow(running);
  return (
    <div className="space-y-2">
      <ol aria-label={label} className="divide-y rounded-xl border bg-card">
        {stages.map((stage) => {
          const elapsed =
            stage.status === "running" && stage.startedAt
              ? Math.max(0, (now - new Date(stage.startedAt).getTime()) / 1000)
              : null;
          const seconds = stage.seconds ?? elapsed;
          const share =
            stage.progress && stage.progress.total > 0
              ? Math.min(1, stage.progress.done / stage.progress.total)
              : null;
          return (
            <li
              key={stage.key}
              className={cn(
                "flex flex-wrap items-start gap-x-3 gap-y-1 px-4 py-2.5",
                stage.status === "waiting" && "text-muted-foreground",
              )}
            >
              <span className="mt-0.5">
                <StatusIcon status={stage.status} />
              </span>
              <div className="min-w-0 flex-1 basis-48">
                <p className="text-small font-medium">
                  {stage.label}
                  <span className="sr-only">: {statusWords[stage.status]}</span>
                </p>
                {stage.facts && stage.facts.length > 0 && (
                  <p className="tabular text-caption text-muted-foreground">
                    {stage.facts.join(" · ")}
                  </p>
                )}
                {stage.progress && share !== null && stage.status === "running" && (
                  <div className="mt-1.5 space-y-1">
                    <div className="h-1 overflow-hidden rounded-full bg-muted" aria-hidden>
                      <div
                        className="h-full rounded-full bg-accent transition-[width] duration-500"
                        style={{ width: `${String(share * 100)}%` }}
                      />
                    </div>
                    <p
                      className="tabular text-caption text-muted-foreground"
                      role="progressbar"
                      aria-label={`${stage.label}: ${stage.progress.unit} done`}
                      aria-valuemin={0}
                      aria-valuemax={stage.progress.total}
                      aria-valuenow={stage.progress.done}
                    >
                      {stage.progress.done.toLocaleString()} of{" "}
                      {stage.progress.total.toLocaleString()} {stage.progress.unit}
                    </p>
                  </div>
                )}
                {stage.error && (stage.status === "retrying" || stage.status === "failed") && (
                  <p
                    className={cn(
                      "mt-1 text-caption",
                      stage.status === "failed" ? "text-destructive" : "text-foreground",
                    )}
                  >
                    {stage.error}
                  </p>
                )}
              </div>
              <span className="tabular ml-auto text-caption text-muted-foreground">
                {seconds !== null && stage.status !== "waiting" ? formatSeconds(seconds) : ""}
              </span>
            </li>
          );
        })}
      </ol>
      {note && <p className="text-caption text-muted-foreground">{note}</p>}
    </div>
  );
}
