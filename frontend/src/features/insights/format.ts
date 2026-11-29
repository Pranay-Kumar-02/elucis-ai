/** Whole percent from 10% up; one decimal below, so small shares never read as 0%. */
export const percent = (x: number): string =>
  x > 0 && x < 0.1 ? `${(x * 100).toFixed(1)}%` : `${String(Math.round(x * 100))}%`;
