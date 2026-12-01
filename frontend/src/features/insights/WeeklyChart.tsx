import { formatDay } from "@/features/imports/labels";
import type { WeekOut } from "@/lib/api/types";

/** A column with a 4 px rounded data end and a square foot on the baseline. */
function columnPath(x: number, y: number, w: number, h: number): string {
  const r = Math.min(4, w / 2, h);
  return `M${String(x)},${String(y + h)}V${String(y + r)}Q${String(x)},${String(y)} ${String(x + r)},${String(y)}H${String(x + w - r)}Q${String(x + w)},${String(y)} ${String(x + w)},${String(y + r)}V${String(y + h)}Z`;
}

/** A clean axis maximum: 1, 2, 5 or 10 times a power of ten, at or above the data. */
function niceMax(n: number): number {
  if (n <= 5) return Math.max(1, n);
  const power = 10 ** Math.floor(Math.log10(n));
  return [1, 2, 5, 10].map((m) => m * power).find((v) => v >= n) ?? 10 * power;
}

const shortDay = (iso: string) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });

/**
 * Weekly volume as columns: one series, so no legend; lagoon, or ember for a pain point (the
 * only colour that carries meaning here); recessive hairline
 * axis; a tooltip per column on a hit target taller than the mark; a text summary for screen
 * readers. Counts come straight from the API (SQL); nothing is estimated here.
 */
export function WeeklyChart({
  weeks,
  label,
  compact = false,
  tone = "default",
}: {
  weeks: WeekOut[];
  label: string;
  compact?: boolean;
  tone?: "default" | "pain";
}) {
  const colour = tone === "pain" ? "text-ember-bar" : "text-lagoon";
  if (weeks.length === 0) {
    return <span className="text-small text-ink-3">No dated feedback</span>;
  }
  const summary = `${label}: ${weeks.map((w) => `week of ${w.start} ${String(w.n)}`).join(", ")}`;

  if (compact) {
    const shown = weeks.slice(-12);
    const max = Math.max(...shown.map((w) => w.n), 1);
    const bar = 5;
    const gap = 2;
    const height = 24;
    const width = shown.length * (bar + gap) - gap;
    return (
      <svg role="img" aria-label={summary} width={width} height={height} className={colour}>
        {shown.map((w, i) => {
          const h = w.n === 0 ? 0 : Math.max(2, (w.n / max) * height);
          return (
            <g key={w.week}>
              <title>{`Week of ${formatDay(w.start)}: ${String(w.n)}`}</title>
              <rect x={i * (bar + gap)} y={0} width={bar} height={height} fill="transparent" />
              {h > 0 && (
                <path
                  d={columnPath(i * (bar + gap), height - h, bar, h)}
                  fill="currentColor"
                  opacity={i === shown.length - 1 ? 1 : 0.55}
                />
              )}
            </g>
          );
        })}
      </svg>
    );
  }

  const top = niceMax(Math.max(...weeks.map((w) => w.n)));
  const plotH = 120;
  const axisW = 32;
  const slot = Math.min(32, Math.max(10, Math.floor(440 / weeks.length)));
  const bar = Math.min(24, slot - 2);
  const width = axisW + weeks.length * slot;
  // Headroom so the top tick label is not clipped.
  const pad = 8;
  const height = plotH + 22 + pad;
  const ticks = [0, top / 2, top].filter((t) => Number.isInteger(t));
  const labelEvery = Math.ceil(weeks.length / 6);
  return (
    <div className="overflow-x-auto">
      <svg role="img" aria-label={summary} width={width} height={height} className={colour}>
        <g transform={`translate(0 ${String(pad)})`}>
          {ticks.map((t) => {
            const y = plotH - (t / top) * plotH + 0.5;
            return (
              <g key={t}>
                <line
                  x1={axisW}
                  x2={width}
                  y1={y}
                  y2={y}
                  className="stroke-hairline"
                  strokeWidth={1}
                />
                <text x={axisW - 6} y={y + 3} textAnchor="end" className="fill-ink-3 text-[11px]">
                  {t.toLocaleString()}
                </text>
              </g>
            );
          })}
          {weeks.map((w, i) => {
            const x = axisW + i * slot + (slot - bar) / 2;
            const h = w.n === 0 ? 0 : Math.max(2, (w.n / top) * plotH);
            return (
              <g key={w.week} className="group">
                <title>{`Week of ${formatDay(w.start)}: ${String(w.n)} record${w.n === 1 ? "" : "s"}`}</title>
                <rect x={axisW + i * slot} y={0} width={slot} height={plotH} fill="transparent" />
                {h > 0 && (
                  <path
                    d={columnPath(x, plotH - h, bar, h)}
                    fill="currentColor"
                    className="opacity-80 transition-opacity duration-100 group-hover:opacity-100"
                  />
                )}
                {i % labelEvery === 0 && (
                  <text
                    x={x + bar / 2}
                    y={plotH + 16}
                    textAnchor="middle"
                    className="fill-ink-3 text-[11px]"
                  >
                    {shortDay(w.start)}
                  </text>
                )}
              </g>
            );
          })}
        </g>
      </svg>
    </div>
  );
}
