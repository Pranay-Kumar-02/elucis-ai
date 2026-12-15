import { formatDay } from "@/features/imports/labels";
import {
  DAY,
  MAX_SERIES,
  SERIES_COLOURS,
  dimensionLabel,
  formatValue,
  niceMax,
  runs,
  shortDay,
  toTime,
} from "@/features/metrics/chart";
import type { SeriesOut } from "@/lib/api/types";

/**
 * One metric over time, a 2 px line per dimension on one y-axis from zero, on a true date
 * scale. Every stored value has an 8 px marker with a tooltip; missing values break the line.
 * Releases are dashed markers at their dates (AC-ANA-02). A legend and end labels name the
 * dimensions, so colour never carries identity alone; the table view lists every value.
 */
export function MetricChart({ data, dimensions }: { data: SeriesOut; dimensions: string[] }) {
  const shown = data.series.filter((s) => dimensions.indexOf(s.dimension) < MAX_SERIES);
  const values = shown.flatMap((s) => s.points.flatMap((p) => (p.value === null ? [] : [p.value])));
  if (data.dates.length === 0 || values.length === 0) {
    return <p className="text-small text-ink-3">No values in this range.</p>;
  }
  const W = 680;
  const plotH = 200;
  const left = 52;
  const right = 96; // room for end labels
  const top = 22; // room for release labels
  const H = top + plotH + 26;
  const t0 = toTime(data.dates[0] ?? "");
  const t1 = toTime(data.dates[data.dates.length - 1] ?? "");
  const span = Math.max(t1 - t0, DAY);
  const single = t1 === t0;
  const x = (iso: string) =>
    single
      ? left + (W - left - right) / 2
      : left + ((toTime(iso) - t0) / span) * (W - left - right);
  const yMax = niceMax(Math.max(...values));
  const y = (v: number) => top + plotH - (v / yMax) * plotH;
  const ticks = [0, yMax / 2, yMax];
  const labelEvery = Math.max(1, Math.ceil(data.dates.length / 6));

  // End labels: at each line's last stored value, nudged apart so they never overlap.
  const ends = shown
    .map((s) => {
      const last = [...s.points].reverse().find((p) => p.value !== null);
      return last?.value == null ? null : { dim: s.dimension, at: y(last.value), x: x(last.date) };
    })
    .filter((e): e is { dim: string; at: number; x: number } => e !== null)
    .sort((a, b) => a.at - b.at);
  for (let i = 1; i < ends.length; i++) {
    const prev = ends[i - 1];
    const cur = ends[i];
    if (prev && cur && cur.at - prev.at < 13) cur.at = prev.at + 13;
  }

  const summary = `${data.metric.name}: ${shown
    .map(
      (s) =>
        `${dimensionLabel(s.dimension)} ${s.points
          .map((p) => `${p.date} ${p.value === null ? "no data" : formatValue(p.value)}`)
          .join(", ")}`,
    )
    .join("; ")}`;

  return (
    <div className="overflow-x-auto">
      <svg
        role="img"
        aria-label={summary}
        viewBox={`0 0 ${String(W)} ${String(H)}`}
        className="h-auto w-full min-w-[520px]"
      >
        {ticks.map((t) => (
          <g key={t}>
            <line
              x1={left}
              x2={W - right}
              y1={y(t) + 0.5}
              y2={y(t) + 0.5}
              className="stroke-hairline"
              strokeWidth={1}
            />
            <text x={left - 8} y={y(t) + 4} textAnchor="end" className="fill-ink-3 text-[11px]">
              {formatValue(t)}
            </text>
          </g>
        ))}
        {data.dates.map((d, i) =>
          i % labelEvery === 0 || i === data.dates.length - 1 ? (
            <text
              key={d}
              x={x(d)}
              y={top + plotH + 18}
              textAnchor="middle"
              className="fill-ink-3 text-[11px]"
            >
              {shortDay(d)}
            </text>
          ) : null,
        )}
        {data.releases.map((r) => (
          <g key={r.id}>
            <title>{`Release ${r.version}, ${formatDay(r.released_on)}${r.notes ? `: ${r.notes}` : ""}`}</title>
            <line
              x1={x(r.released_on)}
              x2={x(r.released_on)}
              y1={top - 4}
              y2={top + plotH}
              className="stroke-ink-3"
              strokeWidth={1}
              strokeDasharray="3 3"
            />
            <text
              x={x(r.released_on)}
              y={top - 8}
              textAnchor="middle"
              className="fill-ink-2 text-[11px] font-medium"
            >
              {r.version}
            </text>
          </g>
        ))}
        {shown.map((s) => {
          const colour = SERIES_COLOURS[dimensions.indexOf(s.dimension)];
          const segments = runs(s.points.map((p) => ({ value: p.value, item: p })));
          return (
            <g key={s.dimension} className={colour}>
              {segments.map((seg) =>
                seg.length > 1 ? (
                  <polyline
                    key={seg[0]?.date}
                    points={seg
                      .map((p) => `${String(x(p.date))},${String(y(p.value ?? 0))}`)
                      .join(" ")}
                    fill="none"
                    stroke="currentColor"
                    strokeWidth={2}
                    strokeLinejoin="round"
                    strokeLinecap="round"
                  />
                ) : null,
              )}
              {s.points.map((p) =>
                p.value === null ? null : (
                  <g key={p.date}>
                    <title>{`${dimensionLabel(s.dimension)}, ${formatDay(p.date)}: ${formatValue(p.value)}`}</title>
                    <circle cx={x(p.date)} cy={y(p.value)} r={10} fill="transparent" />
                    <circle
                      cx={x(p.date)}
                      cy={y(p.value)}
                      r={4}
                      fill="currentColor"
                      className="stroke-surface"
                      strokeWidth={2}
                    />
                  </g>
                ),
              )}
            </g>
          );
        })}
        {shown.length > 1 &&
          ends.map((e) => (
            <text key={e.dim} x={e.x + 10} y={e.at + 4} className="fill-ink-2 text-[11px]">
              {dimensionLabel(e.dim)}
            </text>
          ))}
      </svg>
    </div>
  );
}
