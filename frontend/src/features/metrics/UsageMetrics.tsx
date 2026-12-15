import { AlertTriangle, Trash2 } from "lucide-react";
import { useId, useState, type SubmitEvent } from "react";
import { Link } from "react-router";

import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { formatDay } from "@/features/imports/labels";
import { dimensionLabel, formatValue } from "@/features/metrics/chart";
import { useMetricLinkChange, useMetrics } from "@/features/metrics/queries";
import { Sparkline } from "@/features/metrics/Sparkline";
import type { LinkedMetricOut, MetricRelation, PriorityOut } from "@/lib/api/types";

const directionLabel: Record<LinkedMetricOut["direction"], string> = {
  up: "Rising",
  down: "Falling",
  flat: "Steady",
  too_few: "Too few values for a trend",
};

const pctText = (x: number) => `${String(Math.round(x * 100))}%`;

/** One linked metric: sparkline, latest value, direction and any conflict, both sides named. */
export function LinkedMetric({
  metric,
  onRemove,
  removing,
}: {
  metric: LinkedMetricOut;
  onRemove?: () => void;
  removing?: boolean;
}) {
  const name = `${metric.metric_name}${metric.dimension ? ` · ${metric.dimension}` : ""}`;
  return (
    <li className="space-y-2 rounded-lg border p-3">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1">
          <p className="text-small font-medium text-ink">{name}</p>
          <p className="text-caption text-ink-3">
            {metric.expected_relation === "positive"
              ? "Expected to move with demand"
              : "Expected to move against demand"}
          </p>
        </div>
        <Sparkline metric={metric} />
        <div className="text-right">
          <p className="text-small font-semibold text-ink tabular-nums">
            {metric.latest_value === null ? "No values" : formatValue(metric.latest_value)}
          </p>
          <p className="text-caption text-ink-3">
            {metric.latest_on ? formatDay(metric.latest_on) : ""}
            {metric.direction !== "too_few" && metric.change !== null
              ? ` · ${directionLabel[metric.direction]} ${pctText(metric.change)}`
              : ` · ${directionLabel[metric.direction]}`}
            {metric.share !== null && ` · ${pctText(metric.share)} of all`}
          </p>
        </div>
        {onRemove && (
          <Button
            variant="ghost"
            size="sm"
            aria-label={`Unlink ${name}`}
            disabled={removing}
            onClick={onRemove}
          >
            <Trash2 aria-hidden className="size-4" />
          </Button>
        )}
      </div>
      {metric.conflict && (
        <p className="flex gap-2 rounded-md bg-warning/10 px-3 py-2 text-small text-ink-2">
          <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0 text-warning" />
          <span>
            <span className="font-medium text-ink">Feedback and usage disagree. </span>
            {metric.conflict} Both signals are shown; neither is chosen.
          </span>
        </p>
      )}
    </li>
  );
}

function LinkForm({ ws, item, onDone }: { ws: string; item: PriorityOut; onDone: () => void }) {
  const id = useId();
  const metrics = useMetrics(ws);
  const { create } = useMetricLinkChange(ws);
  const items = metrics.data?.items ?? [];
  const [metricId, setMetricId] = useState("");
  const chosen = items.find((m) => m.id === metricId) ?? items[0];
  const [dimension, setDimension] = useState<string | null>(null);
  const [relation, setRelation] = useState<MetricRelation>("positive");
  if (metrics.isPending) return <p className="text-small text-ink-3">Loading metrics…</p>;
  if (metrics.isError) {
    return <ErrorAlert error={metrics.error} title="Metrics could not load" />;
  }
  if (!chosen) {
    return (
      <p className="text-small text-ink-3">
        No product metrics yet. <Link to="/imports">Import a metrics file</Link> to link one.
      </p>
    );
  }
  const dim = dimension ?? chosen.dimensions[0] ?? "";
  const submit = (e: SubmitEvent<HTMLFormElement>) => {
    e.preventDefault();
    create.mutate(
      {
        kind: item.kind,
        item_id: item.id,
        metric_id: chosen.id,
        dimension: dim,
        expected_relation: relation,
      },
      { onSuccess: onDone },
    );
  };
  return (
    <form onSubmit={submit} className="space-y-3 rounded-lg border p-3" aria-label="Link a metric">
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="space-y-1.5">
          <Label htmlFor={`${id}-metric`}>Metric</Label>
          <NativeSelect
            id={`${id}-metric`}
            value={chosen.id}
            onChange={(e) => {
              setMetricId(e.target.value);
              setDimension(null);
            }}
          >
            {items.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </NativeSelect>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={`${id}-dimension`}>Dimension</Label>
          <NativeSelect
            id={`${id}-dimension`}
            value={dim}
            onChange={(e) => {
              setDimension(e.target.value);
            }}
          >
            {chosen.dimensions.map((d) => (
              <option key={d} value={d}>
                {dimensionLabel(d)}
              </option>
            ))}
          </NativeSelect>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={`${id}-relation`}>Expected relation</Label>
          <NativeSelect
            id={`${id}-relation`}
            value={relation}
            onChange={(e) => {
              setRelation(e.target.value as MetricRelation);
            }}
          >
            <option value="positive">Moves with demand (usage)</option>
            <option value="negative">Moves against demand (e.g. drop-off)</option>
          </NativeSelect>
        </div>
      </div>
      {create.isError && <ErrorAlert error={create.error} title="The metric was not linked" />}
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={create.isPending}>
          {create.isPending ? "Linking…" : "Link metric"}
        </Button>
        <Button type="button" variant="ghost" size="sm" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/** The item's linked usage metrics on Priorities (FR-ANA-04, FR-ANA-05; IMP-74). */
export function UsageMetrics({
  ws,
  item,
  canEdit,
}: {
  ws: string;
  item: PriorityOut;
  canEdit: boolean;
}) {
  const [adding, setAdding] = useState(false);
  const { remove } = useMetricLinkChange(ws);
  return (
    <section aria-labelledby={`usage-${item.id}`} className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id={`usage-${item.id}`} className="text-section font-semibold">
          Usage metrics
        </h3>
        {canEdit && !adding && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              setAdding(true);
            }}
          >
            Link a metric
          </Button>
        )}
      </div>
      {item.metrics.length === 0 && !adding && (
        <p className="text-small text-ink-3">
          No product metric is linked. Linking one shows how usage moves beside the feedback.
        </p>
      )}
      {item.metrics.length > 0 && (
        <ul className="space-y-2">
          {item.metrics.map((m) => (
            <LinkedMetric
              key={m.link_id}
              metric={m}
              removing={remove.isPending}
              {...(canEdit && {
                onRemove: () => {
                  remove.mutate(m.link_id);
                },
              })}
            />
          ))}
        </ul>
      )}
      {remove.isError && <ErrorAlert error={remove.error} title="The metric was not unlinked" />}
      {adding && (
        <LinkForm
          ws={ws}
          item={item}
          onDone={() => {
            setAdding(false);
          }}
        />
      )}
    </section>
  );
}
