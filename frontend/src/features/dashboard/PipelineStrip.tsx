import { AlertTriangle, ArrowRight, Check, Circle, Loader2 } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";

import { isActive } from "@/features/analysis/queries";
import { formatWhen } from "@/features/imports/labels";
import type { ImportOut, InsightsOut, RunOut, StageStatus } from "@/lib/api/types";
import { cn } from "@/lib/utils";

interface Step {
  name: string;
  detail: ReactNode;
  status: StageStatus;
}

const sum = (values: Record<string, number> | undefined) =>
  Object.values(values ?? {}).reduce((a, b) => a + b, 0);
const count = (n: number, one: string) => `${n.toLocaleString()} ${one}${n === 1 ? "" : "s"}`;

const statusWords: Record<StageStatus, string> = {
  waiting: "Waiting",
  running: "Running",
  done: "Done",
  retrying: "Stopped, will retry",
  failed: "Failed",
};

/** The analysis stages behind each step of the strip. */
const runSteps = {
  Filter: ["screen"],
  Embed: ["embed"],
  Classify: ["classify"],
  Group: ["cluster", "stats", "name", "requests"],
  Done: ["activate"],
};

/** Several stages as one status: a problem first, then what is running, then what is left. */
function combined(run: RunOut, names: string[]): StageStatus {
  const found = (run.stages ?? []).filter((s) => names.includes(s.name)).map((s) => s.status);
  if (found.length === 0) return "waiting";
  if (found.includes("failed")) return "failed";
  if (found.includes("retrying")) return "retrying";
  if (found.every((s) => s === "done")) return "done";
  return found.some((s) => s === "running" || s === "done") ? "running" : "waiting";
}

function importSteps(imports: ImportOut[]): Step[] {
  // Feedback only: metric rows are usage data, never cleaned, masked or analysed here.
  const done = imports.filter((i) => i.report && i.source_type !== "metrics");
  const received = done.reduce((n, i) => n + (i.report?.received ?? 0), 0);
  const kept = done.reduce((n, i) => n + (i.report?.imported ?? 0), 0);
  const masked = done.reduce((n, i) => n + sum(i.report?.pii_masked), 0);
  const status = done.length > 0 ? "done" : "waiting";
  return [
    { name: "Validate", detail: `${count(received, "row")} read`, status },
    {
      name: "Clean",
      detail: `${kept.toLocaleString()} kept, ${(received - kept).toLocaleString()} set aside`,
      status,
    },
    { name: "Mask", detail: `${count(masked, "personal detail")} masked`, status },
  ];
}

/** The steps of the analysis: the running one's live state, or what the current one stored. */
function analysisSteps(
  imports: ImportOut[],
  data: InsightsOut | undefined,
  current: RunOut | null | undefined,
  latest: RunOut | null | undefined,
): Step[] {
  if (latest && isActive(latest)) {
    return Object.entries(runSteps).map(([name, stages]) => {
      const status = combined(latest, stages);
      const live =
        latest.progress?.step && stages.includes(latest.progress.step) ? latest.progress : null;
      return {
        name,
        status,
        detail:
          status === "running" && typeof live?.done === "number" && typeof live.total === "number"
            ? `${live.done.toLocaleString()} of ${live.total.toLocaleString()}`
            : statusWords[status],
      };
    });
  }
  const report = current?.report;
  const screened = current?.stages?.find((s) => s.name === "screen" && s.status === "done");
  const flagged =
    screened?.counts["excluded"] ??
    imports.reduce((n, i) => n + (i.report?.filtered["spam"] ?? 0), 0);
  const ranked = data ? data.pain_points + data.requests.length : null;
  return [
    {
      name: "Filter",
      detail: flagged === 0 ? "No spam or injection found" : `${flagged.toLocaleString()} left out`,
      status: "done",
    },
    { name: "Embed", detail: count(report?.embedded ?? 0, "record"), status: "done" },
    {
      name: "Classify",
      detail: `${(report?.classified ?? 0).toLocaleString()} labelled`,
      status: "done",
    },
    {
      name: "Group",
      detail: data
        ? `${count(data.themes.length, "theme")}, ${count(data.requests.length, "request group")}`
        : "Themes and request groups",
      status: "done",
    },
    {
      name: "Done",
      detail:
        ranked === null ? (
          "Ready to explore"
        ) : (
          <Link
            to="/priorities"
            className="inline-flex items-center gap-1 font-medium text-accent-text underline-offset-4 hover:underline"
          >
            {ranked === 1 ? "1 priority" : `${ranked.toLocaleString()} priorities`}
            <ArrowRight className="size-3.5" aria-hidden />
          </Link>
        ),
      status: "done",
    },
  ];
}

function StepIcon({ status }: { status: StageStatus }) {
  const size = "size-3.5 shrink-0";
  if (status === "done") return <Check className={cn(size, "text-success")} aria-hidden />;
  if (status === "running")
    return (
      <Loader2 className={cn(size, "text-accent-text motion-safe:animate-spin")} aria-hidden />
    );
  if (status === "waiting") return <Circle className={cn(size, "text-ink-3")} aria-hidden />;
  return (
    <AlertTriangle
      className={cn(size, status === "failed" ? "text-destructive" : "text-warning")}
      aria-hidden
    />
  );
}

/**
 * From raw feedback to decisions in eight steps: the first three are counted from the import
 * reports, the rest from the analysis. While an analysis runs, its steps show live states.
 */
export function PipelineStrip({
  imports,
  data,
  current,
  latest,
}: {
  imports: ImportOut[];
  data: InsightsOut | undefined;
  current: RunOut | null | undefined;
  latest: RunOut | null | undefined;
}) {
  const steps = [...importSteps(imports), ...analysisSteps(imports, data, current, latest)];
  const running = latest && isActive(latest);
  return (
    <section
      aria-labelledby="pipeline-heading"
      className="space-y-4 rounded-2xl border bg-card p-5 sm:p-7"
    >
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h2 id="pipeline-heading" className="text-section font-semibold">
          From raw feedback to decisions
        </h2>
        <p className="text-small text-ink-2">
          {running
            ? "An analysis is running"
            : current?.finished_at && `Last run finished ${formatWhen(current.finished_at)}`}
        </p>
      </div>
      <ol className="grid grid-cols-2 gap-2.5 sm:grid-cols-4 2xl:grid-cols-8">
        {steps.map((step, i) => (
          <li
            key={step.name}
            className={cn(
              "flex animate-rise flex-col gap-1.5 rounded-xl border border-t-2 bg-surface-2 p-4",
              step.status === "waiting" ? "border-t-hairline-strong" : "border-t-accent",
            )}
            style={{ animationDelay: `${String(i * 60)}ms` }}
          >
            <p className="flex items-center gap-2 text-small text-ink-2">
              <StepIcon status={step.status} />
              Step {i + 1}
              <span className="sr-only">: {statusWords[step.status]}</span>
            </p>
            <h3 className="text-heading font-semibold">{step.name}</h3>
            <p className="text-small text-ink-2">{step.detail}</p>
          </li>
        ))}
      </ol>
    </section>
  );
}
