import type { PipelineStage } from "@/components/pipeline/PipelineStages";
import type { ImportOut } from "@/lib/api/types";

const n = (value: number | undefined) => (value ?? 0).toLocaleString();

/** The ingest job's stages (IMP-80), in the order each batch of rows goes through them. */
export const importStageOrder = ["validate", "clean", "mask", "deduplicate", "filter", "store"];
export const importStageLabels: Record<string, string> = {
  validate: "Validate rows",
  clean: "Clean and standardise",
  mask: "Mask personal details",
  deduplicate: "Remove duplicates",
  filter: "Spam and AI-instruction filter",
  store: "Store records",
};
const metricStages = ["validate", "store"];

/** The import's stages for ``PipelineStages``. While it runs, every batch of rows passes all
 * stages, so they run together and show the time spent so far; when it finishes, each shows
 * what it did, counted from the stored rows. Empty for imports made before stages were
 * recorded, and for a failed import (its error is shown instead). */
export function importStages(item: ImportOut): PipelineStage[] {
  const isMetrics = item.source_type === "metrics";
  const order = isMetrics ? metricStages : importStageOrder;
  const report = item.report && "received" in item.report ? item.report : null;
  if (report?.stages) {
    const r = report;
    const s = report.stages;
    const masked = Object.values(r.pii_masked).reduce((a, b) => a + b, 0);
    const facts: Record<string, string[]> = isMetrics
      ? {
          validate: [`${n(r.received)} rows read`, `${n(r.rejected)} rejected`],
          store: [
            `${n(r.imported)} values stored`,
            ...(r.kept_existing ? [`${n(r.kept_existing)} kept the stored value`] : []),
          ],
        }
      : {
          validate: [`${n(r.received)} rows read`, `${n(r.rejected)} rejected`],
          clean: [
            `${n(s.cleaned)} cleaned`,
            `${n(r.filtered["noise"])} filtered as noise`,
            ...(r.failed ? [`${n(r.failed)} failed`] : []),
          ],
          mask: [
            `${n(s.masked_records)} records masked (${n(masked)} details)`,
            ...(r.filtered["pii_failed"]
              ? [`${n(r.filtered["pii_failed"])} excluded, masking failed`]
              : []),
          ],
          deduplicate: [`${n(r.duplicates)} duplicates`],
          filter: [`${n(r.filtered["spam"])} flagged`],
          store: [`${n(r.imported)} records stored`],
        };
    return order.map((key) => ({
      key,
      label: importStageLabels[key] ?? key,
      status: "done" as const,
      facts: facts[key] ?? [],
      seconds: s.seconds[key] ?? 0,
    }));
  }
  if (item.status === "processing" && item.progress) {
    const seconds = item.progress.seconds ?? {};
    return order.map((key) => ({
      key,
      label: importStageLabels[key] ?? key,
      status: "running" as const,
      seconds: seconds[key] ?? 0,
    }));
  }
  return [];
}
