import { describe, expect, it } from "vitest";

import { buildHeadline } from "@/features/insights/headline";
import type { InsightsOut, ThemeOut } from "@/lib/api/types";

const theme = (over: Partial<ThemeOut>): ThemeOut => ({
  id: "t",
  name: "Theme",
  description: null,
  pain_point: false,
  pain_share: 0,
  vocal_flag: false,
  categories: {},
  evidence: [],
  record_count: 10,
  known_customers: 0,
  unknown_identity_records: 10,
  identity_coverage: 0,
  share: 0.1,
  sentiment: {},
  sources: {},
  weekly: [],
  undated: 10,
  trend: "flat",
  ...over,
});

const data = (over: Partial<InsightsOut>): InsightsOut => ({
  run_id: "r",
  run_finished_at: null,
  filters: {},
  records_analysed: 100,
  themes: [],
  unassigned: 0,
  pain_points: 0,
  requests: [],
  source_types: [],
  date_range: { from: null, to: null },
  ...over,
});

describe("buildHeadline", () => {
  it("leads with the first pain point in the ranking and counts the others", () => {
    const praise = theme({ name: "Easy to use", record_count: 40, share: 0.4 });
    const pain = theme({
      name: "Crashes on export",
      pain_point: true,
      record_count: 12,
      share: 0.12,
    });
    const other = theme({ name: "Slow sync", pain_point: true });
    const h = buildHeadline(data({ pain_points: 3 }), [praise, pain, other]);
    expect(h.subject?.name).toBe("Crashes on export");
    expect(h.claim).toBe(" is the loudest pain point in your feedback.");
    expect(h.detail).toBe(
      "12 records raise it, 12% of everything analysed. 2 more pain points follow.",
    );
  });

  it("uses the singular for one record and one more pain point", () => {
    const pain = theme({ name: "Login loop", pain_point: true, record_count: 1, share: 0.004 });
    const h = buildHeadline(data({ pain_points: 2 }), [pain]);
    expect(h.detail).toBe(
      "1 record raises it, 0.4% of everything analysed. 1 more pain point follows.",
    );
  });

  it("names the top theme when nothing is a pain point, and says so", () => {
    const h = buildHeadline(data({}), [
      theme({ name: "Easy to use", record_count: 117, share: 0.059 }),
    ]);
    expect(h.claim).toBe(" is the theme raised most in your feedback.");
    expect(h.detail).toMatch(
      /^117 records raise it, 5\.9% of everything analysed\. No theme is mostly/,
    );
  });

  it("has no subject without themes", () => {
    expect(buildHeadline(data({}), []).subject).toBeNull();
    expect(buildHeadline(data({ records_analysed: 0 }), []).detail).toBe(
      "Nothing to show for these filters.",
    );
  });
});
