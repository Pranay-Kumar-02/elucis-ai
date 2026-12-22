import type { PipelineStage } from "@/components/pipeline/PipelineStages";
import type { RunOut, StageOut } from "@/lib/api/types";

const n = (value: number | undefined) => (value ?? 0).toLocaleString();
const plural = (count: number | undefined, one: string, many: string) =>
  `${n(count)} ${(count ?? 0) === 1 ? one : many}`;

/** Plain names for the run's stages (IMP-80), in the order the worker runs them. */
export const runStageLabels: Record<string, string> = {
  screen: "Spam and AI-instruction filter",
  embed: "Embed: read the meaning of each record",
  classify: "Classify: issues, requests and sentiment",
  cluster: "Group feedback into themes",
  stats: "Count customers and weekly trends",
  name: "Name themes from their evidence",
  requests: "Group feature requests",
  activate: "Done: results published",
};

/** Stages that call a model, in order, for token totals (IMP-82). */
export const tokenStageLabels: Record<string, string> = {
  embed: "Embed",
  classify: "Classify",
  name: "Name themes",
  requests: "Group requests",
  other: "Other",
};

/** What each stage stored, in words; only counts the stage reported are shown. */
type Counts = Partial<
  Record<
    | "checked"
    | "excluded"
    | "newly_flagged"
    | "cleared"
    | "embedded"
    | "failed"
    | "labelled"
    | "by_classifier"
    | "unlabelled"
    | "themes"
    | "grouped"
    | "request_groups"
    | "requests"
    | "carried_over"
    | "reused",
    number
  >
>;

function facts(stage: StageOut): string[] {
  const c: Counts = stage.counts;
  if (stage.status !== "done") return [];
  switch (stage.name) {
    case "screen":
      return [
        plural(c.checked, "record checked", "records checked"),
        `${n(c.excluded)} excluded`,
        ...(c.newly_flagged ? [`${n(c.newly_flagged)} newly flagged`] : []),
        ...(c.cleared ? [`${n(c.cleared)} cleared`] : []),
      ];
    case "embed":
      return [
        `${n(c.embedded)} embedded`,
        ...(c.failed
          ? [plural(c.failed, "record could not be read", "records could not be read")]
          : []),
      ];
    case "classify":
      return [
        `${n(c.labelled)} labelled`,
        ...(c.reused ? [`${n(c.reused)} reused from the last run`] : []),
        ...(c.by_classifier ? [`${n(c.by_classifier)} by the fast classifier`] : []),
        ...(c.unlabelled ? [`${n(c.unlabelled)} not labelled`] : []),
      ];
    case "cluster":
      return [plural(c.themes, "theme", "themes"), `${n(c.grouped)} records grouped`];
    case "name":
      return [plural(c.themes, "theme named", "themes named")];
    case "requests":
      return [
        plural(c.request_groups, "request group", "request groups"),
        `from ${plural(c.requests, "request", "requests")}`,
        ...(c.reused ? [`${n(c.reused)} asks reused from the last run`] : []),
      ];
    case "activate":
      return c.carried_over
        ? [`${n(c.carried_over)} priorities carried over from the last run`]
        : [];
    default:
      return [];
  }
}

const units: Record<string, string> = {
  embed: "records",
  classify: "records",
  name: "themes",
  requests: "feature requests",
};

/** A run's stages for ``PipelineStages``: times and counts from the run, live progress from
 * the job while a counted stage runs. Empty for runs made before stages were recorded. */
export function runStages(run: RunOut): PipelineStage[] {
  const stages = run.stages ?? [];
  if (!stages.some((s) => s.started_at)) return [];
  return stages.map((stage) => {
    const live = run.progress?.step === stage.name ? run.progress : null;
    const counted =
      stage.status === "running" &&
      typeof live?.done === "number" &&
      typeof live.total === "number";
    return {
      key: stage.name,
      label: runStageLabels[stage.name] ?? stage.name,
      status: stage.status,
      facts: facts(stage),
      seconds:
        stage.status === "done" && stage.started_at && stage.finished_at
          ? (new Date(stage.finished_at).getTime() - new Date(stage.started_at).getTime()) / 1000
          : null,
      startedAt: stage.started_at,
      error: stage.error,
      progress: counted
        ? { done: live.done ?? 0, total: live.total ?? 0, unit: units[stage.name] ?? "items" }
        : null,
    };
  });
}

/** Total time of a finished run, from its first stage's start to its last stage's finish. */
export function runSeconds(run: RunOut): number | null {
  if (!run.started_at || !run.finished_at) return null;
  return (new Date(run.finished_at).getTime() - new Date(run.started_at).getTime()) / 1000;
}
