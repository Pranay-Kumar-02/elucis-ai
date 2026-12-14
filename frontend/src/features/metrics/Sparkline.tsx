import { formatDay } from "@/features/imports/labels";
import { formatValue, runs } from "@/features/metrics/chart";
import type { LinkedMetricOut } from "@/lib/api/types";

/**
 * A metric's recent values for one dimension, as a small line: one series, so no legend; the
 * line breaks where a value is missing; the latest value is marked. Values come straight from
 * the stored observations.
 */
export function Sparkline({ metric, width = 96 }: { metric: LinkedMetricOut; width?: number }) {
  const height = 28;
  const pad = 4;
  const values = metric.points.flatMap((p) => (p.value === null ? [] : [p.value]));
  const label = `${metric.metric_name}${metric.dimension ? ` (${metric.dimension})` : ""}: ${metric.points
    .map((p) => `${p.date} ${p.value === null ? "no data" : formatValue(p.value)}`)
    .join(", ")}`;
  if (values.length === 0) return <span className="text-small text-ink-3">No values</span>;
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const n = metric.points.length;
  const x = (i: number) => (n === 1 ? width / 2 : pad + (i / (n - 1)) * (width - 2 * pad));
  const y = (v: number) =>
    hi === lo ? height / 2 : height - pad - ((v - lo) / (hi - lo)) * (height - 2 * pad);
  const indexed = metric.points.map((p, i) => ({ value: p.value, item: { i, v: p.value ?? 0 } }));
  const segments = runs(indexed);
  const lastIndex = metric.points.findLastIndex((p) => p.value !== null);
  const last = metric.points[lastIndex];
  return (
    <svg role="img" aria-label={label} width={width} height={height} className="text-series-1">
      {segments.map((seg) =>
        seg.length > 1 ? (
          <polyline
            key={seg[0]?.i}
            points={seg.map((p) => `${String(x(p.i))},${String(y(p.v))}`).join(" ")}
            fill="none"
            stroke="currentColor"
            strokeWidth={2}
            strokeLinejoin="round"
            strokeLinecap="round"
          />
        ) : (
          <circle
            key={seg[0]?.i}
            cx={x(seg[0]?.i ?? 0)}
            cy={y(seg[0]?.v ?? 0)}
            r={2}
            fill="currentColor"
          />
        ),
      )}
      {last?.value != null && (
        <g>
          <title>{`${formatDay(last.date)}: ${formatValue(last.value)}`}</title>
          <circle
            cx={x(lastIndex)}
            cy={y(last.value)}
            r={3.5}
            fill="currentColor"
            className="stroke-card"
            strokeWidth={1.5}
          />
        </g>
      )}
    </svg>
  );
}
