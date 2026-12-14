/** Fixed categorical order (validated light and dark in styles/index.css); never cycled. */
export const SERIES_COLOURS = ["text-series-1", "text-series-2", "text-series-3", "text-series-4"];
export const SERIES_SWATCHES = ["bg-series-1", "bg-series-2", "bg-series-3", "bg-series-4"];
export const MAX_SERIES = SERIES_COLOURS.length;

export const dimensionLabel = (d: string) => (d === "" ? "All" : d);

export const formatValue = (v: number) => v.toLocaleString(undefined, { maximumFractionDigits: 4 });

/** A clean axis maximum: 1, 2, 2.5, 5 or 10 times a power of ten, at or above the data. */
export function niceMax(n: number): number {
  if (n <= 0) return 1;
  const power = 10 ** Math.floor(Math.log10(n));
  return [1, 2, 2.5, 5, 10].map((m) => m * power).find((v) => v >= n - 1e-12) ?? 10 * power;
}

export const DAY = 86_400_000;
export const toTime = (iso: string) => new Date(`${iso}T00:00:00Z`).getTime();
export const shortDay = (iso: string) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });

/**
 * Runs of consecutive stored values. A null (no value on a date another dimension has) ends
 * a run, so the line breaks there: a gap is shown as a gap, never bridged or filled in.
 */
export function runs<T>(points: { value: number | null; item: T }[]): T[][] {
  const out: T[][] = [];
  let current: T[] = [];
  for (const p of points) {
    if (p.value === null) {
      if (current.length) out.push(current);
      current = [];
    } else current.push(p.item);
  }
  if (current.length) out.push(current);
  return out;
}
