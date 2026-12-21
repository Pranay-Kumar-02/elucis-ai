import type { TokenTotals } from "@/lib/api/types";

const num = new Intl.NumberFormat("en");

/** "12,345 in, 2,100 out over 52 calls (2 without counts)" (IMP-82). */
export function tokensText(t: TokenTotals): string {
  const calls = `${num.format(t.calls)} ${t.calls === 1 ? "call" : "calls"}`;
  const missing =
    t.uncounted > 0 ? ` (${num.format(t.uncounted)} without counts, not in the totals)` : "";
  return `${num.format(t.prompt_tokens)} in, ${num.format(t.output_tokens)} out over ${calls}${missing}`;
}
