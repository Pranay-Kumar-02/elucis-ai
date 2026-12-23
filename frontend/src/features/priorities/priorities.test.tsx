import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import {
  healthyResponse,
  json,
  jsonBody,
  mockFetch,
  renderSignedIn,
  requestPath,
  signedInMe,
  workspaceId,
} from "@/test/utils";
import type { LinkedMetricOut, PrioritiesOut, PriorityOut, ScoringOut } from "@/lib/api/types";

const WS = `/api/v1/workspaces/${workspaceId}`;

function item(over: Partial<PriorityOut>): PriorityOut {
  return {
    kind: "theme",
    id: "theme-1",
    title: "Checkout freezes during payment",
    rank: 1,
    score: 18,
    formula: "12 records × 3 (massive) × 100% ÷ 2 weeks = 18",
    record_count: 12,
    known_customers: 10,
    sources: { review: 9, ticket: 3 },
    trend: "up",
    reach: {
      value: 12,
      label: "12 records",
      origin: "data",
      reasons: ["12 records across 2 source types (review 9, ticket 3)."],
    },
    impact: {
      value: 3,
      label: "massive",
      origin: "data",
      reasons: ["Mostly bug reports (100%): high (2).", "92% negative, at least half: raised."],
    },
    confidence: {
      value: 1,
      label: "high",
      origin: "data",
      reasons: ["Not lowered: 12 records, consistent labels (100%)."],
    },
    effort: {
      value: 2,
      label: "2 weeks",
      origin: "default",
      reasons: ["Default of 2 weeks until someone estimates it."],
      set_at: null,
    },
    ease: null,
    carried_over: false,
    metrics: [],
    ...over,
  };
}

const checkout = item({});
const darkMode = item({
  kind: "request",
  id: "req-1",
  title: "Add dark mode",
  rank: 2,
  score: 6,
  formula: "12 records × 1 (medium) × 100% ÷ 2 weeks = 6",
  impact: { value: 1, label: "medium", origin: "data", reasons: ["Mostly feature requests."] },
  carried_over: true,
});

const rice: ScoringOut = {
  framework: "rice",
  name: "RICE",
  formula: "Reach × Impact × Confidence ÷ Effort",
  weights: null,
  usage_reach_metric_id: null,
  usage_reach_metric_name: null,
  version: 0,
  changed_at: null,
};

const list: PrioritiesOut = {
  run_id: "run-1",
  run_finished_at: "2026-11-27T09:02:00Z",
  default_effort_weeks: 2,
  scoring: rice,
  items: [checkout, darkMode],
};

const themeDetail = {
  id: "theme-1",
  evidence: [
    {
      record_id: "7f3c0000-0000-4000-8000-000000000000",
      text: "Checkout spins forever after I tap Pay.",
      occurred_at: "2026-10-02T00:00:00Z",
      rating: 1,
      source_type: "review",
      cited: true,
      phrase: null,
    },
  ],
};

describe("priorities page (IMP-50)", () => {
  it("ranks items and shows every input with its origin, reasons and evidence", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/priorities`]: () => json(list),
      [`${WS}/themes/theme-1`]: () => json(themeDetail),
    });
    await renderSignedIn("/priorities");
    expect(await screen.findByRole("heading", { level: 1, name: "Priorities" })).toBeVisible();
    const ranking = await screen.findByRole("region", { name: "Ranking" });
    const rows = within(ranking).getAllByRole("button", { name: /Checkout|dark mode/ });
    expect(rows.map((r) => r.textContent)).toEqual([
      expect.stringContaining("Checkout freezes during payment"),
      expect.stringContaining("Add dark mode"),
    ]);
    // The top item is open with its score worked out and every input explained.
    const dossier = screen.getByRole("article");
    expect(within(dossier).getByText(checkout.formula)).toBeVisible();
    for (const name of ["Reach", "Impact", "Confidence", "Effort"]) {
      expect(within(dossier).getByRole("region", { name })).toBeVisible();
    }
    expect(within(dossier).getByText("Default, not estimated")).toBeVisible();
    expect(within(dossier).queryByText(/Carried over/)).toBeNull();
    expect(within(dossier).getByText("Mostly bug reports (100%): high (2).")).toBeVisible();
    expect(within(dossier).getByText("Tickets 3")).toBeVisible();
    expect(
      await within(dossier).findByRole("button", { name: "Open record E-7f3c00" }),
    ).toBeVisible();

    // Carried over from the previous run (IMP-54): said in the row and in the dossier.
    expect(rows[1]).toHaveTextContent("Carried over from previous run");
    await userEvent.click(within(ranking).getByRole("button", { name: /Add dark mode/ }));
    const carried = screen.getByRole("article");
    expect(within(carried).getByText(darkMode.formula)).toBeVisible();
    expect(
      within(carried).getByText(
        "Carried over from previous run, with its effort and roadmap place",
      ),
    ).toBeVisible();
  });

  it("saves an effort estimate and shows which items moved", async () => {
    let saved = false;
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/priorities`]: () =>
        json(
          saved
            ? {
                ...list,
                items: [
                  { ...darkMode, rank: 1, score: 24 },
                  { ...checkout, rank: 2 },
                ],
              }
            : list,
        ),
      [`${WS}/priorities/request/req-1/effort`]: () => {
        saved = true;
        return json({ ...darkMode, rank: 1, score: 24 });
      },
      [`${WS}/requests/req-1`]: () => json({ id: "req-1", evidence: [] }),
      [`${WS}/themes/theme-1`]: () => json(themeDetail),
    });
    await renderSignedIn("/priorities");
    await userEvent.click(await screen.findByRole("button", { name: /Add dark mode/ }));
    const field = screen.getByLabelText("Your estimate (person-weeks)");
    await userEvent.clear(field);
    await userEvent.type(field, "0");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(screen.getByText(/Enter a number of weeks above 0/)).toBeVisible();

    await userEvent.clear(field);
    await userEvent.type(field, "0.5");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => {
      expect(screen.getAllByText(/Moved (up|down)/)).toHaveLength(2);
    });
    const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT");
    expect(requestPath(put?.[0] ?? "")).toBe(`${WS}/priorities/request/req-1/effort`);
    expect(jsonBody(put?.[1])).toEqual({ weeks: 0.5 });
  });

  it("lets Viewers read but not change the estimate", async () => {
    mockFetch({
      "/api/v1/auth/me": () =>
        json({
          ...signedInMe,
          memberships: [{ ...signedInMe.memberships[0], role: "viewer" }],
        }),
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/priorities`]: () => json(list),
      [`${WS}/themes/theme-1`]: () => json(themeDetail),
    });
    await renderSignedIn("/priorities");
    expect(await screen.findByText("Editors and Owners can change the estimate.")).toBeVisible();
    expect(screen.queryByLabelText("Your estimate (person-weeks)")).toBeNull();
    const scoring = screen.getByRole("region", { name: "Scoring framework: RICE" });
    expect(within(scoring).getByText(/Owners can change the framework/)).toBeVisible();
    expect(within(scoring).queryByRole("button", { name: "Change framework" })).toBeNull();
  });

  it("lets an Owner switch to Weighted scoring and re-ranks with the new formula", async () => {
    let saved = false;
    const weights = { reach: 1, impact: 4, confidence: 2, ease: 2 };
    const weighted: ScoringOut = {
      framework: "weighted",
      name: "Weighted",
      formula: "Weighted average of Reach, Impact, Confidence and Ease, as a score out of 100",
      weights,
      usage_reach_metric_id: null,
      usage_reach_metric_name: null,
      version: 1,
      changed_at: "2026-12-14T10:00:00Z",
    };
    const ease = { value: 8, label: "8 of 10", origin: "default" as const, reasons: ["Ease 8."] };
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/priorities`]: () =>
        json(
          saved
            ? {
                ...list,
                scoring: weighted,
                items: [
                  { ...darkMode, rank: 1, score: 61.11, formula: "100 × (…) ÷ 9 = 61.11", ease },
                  { ...checkout, rank: 2, score: 58, formula: "100 × (…) ÷ 9 = 58", ease },
                ],
              }
            : list,
        ),
      [`${WS}/scoring`]: () => {
        saved = true;
        return json(weighted);
      },
      [`${WS}/requests/req-1`]: () => json({ id: "req-1", evidence: [] }),
      [`${WS}/themes/theme-1`]: () => json(themeDetail),
    });
    await renderSignedIn("/priorities");
    const panel = await screen.findByRole("region", { name: "Scoring framework: RICE" });
    expect(within(panel).getByText("Reach × Impact × Confidence ÷ Effort")).toBeVisible();
    await userEvent.click(within(panel).getByRole("button", { name: "Change framework" }));
    await userEvent.selectOptions(within(panel).getByLabelText("Framework"), "weighted");
    for (const name of ["Reach weight", "Impact weight", "Confidence weight", "Ease weight"]) {
      await userEvent.clear(within(panel).getByLabelText(name));
      await userEvent.type(within(panel).getByLabelText(name), "0");
    }
    await userEvent.click(within(panel).getByRole("button", { name: "Save framework" }));
    expect(within(panel).getByText("At least one weight must be above 0.")).toBeVisible();
    // One weight out of range marks only that field.
    await userEvent.clear(within(panel).getByLabelText("Reach weight"));
    await userEvent.type(within(panel).getByLabelText("Reach weight"), "11");
    await userEvent.type(within(panel).getByLabelText("Impact weight"), "1");
    await userEvent.click(within(panel).getByRole("button", { name: "Save framework" }));
    expect(within(panel).getByText("Each weight is between 0 and 10.")).toBeVisible();
    expect(within(panel).getByLabelText("Reach weight")).toHaveAttribute("aria-invalid", "true");
    expect(within(panel).getByLabelText("Impact weight")).not.toHaveAttribute("aria-invalid");

    for (const [name, value] of [
      ["Reach weight", "1"],
      ["Impact weight", "4"],
      ["Confidence weight", "2"],
      ["Ease weight", "2"],
    ] as const) {
      await userEvent.clear(within(panel).getByLabelText(name));
      await userEvent.type(within(panel).getByLabelText(name), value);
    }
    await userEvent.click(within(panel).getByRole("button", { name: "Save framework" }));
    expect(
      await screen.findByRole("region", { name: "Scoring framework: Weighted" }),
    ).toBeVisible();
    const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT");
    expect(requestPath(put?.[0] ?? "")).toBe(`${WS}/scoring`);
    expect(jsonBody(put?.[1])).toEqual({
      framework: "weighted",
      weights,
      usage_reach_metric_id: null,
    });
    await waitFor(() => {
      expect(screen.getAllByText(/Moved (up|down)/)).toHaveLength(2);
    });
    const dossier = screen.getByRole("article");
    expect(within(dossier).getByText(/Rank 1 · Weighted average/)).toBeVisible();
    expect(within(dossier).getByText("100 × (…) ÷ 9 = 61.11")).toBeVisible();
    expect(within(dossier).getByRole("region", { name: "Ease" })).toBeVisible();
  });

  it("explains an empty state instead of showing zeros", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/priorities`]: () => json({ ...list, run_id: null, items: [] }),
    });
    await renderSignedIn("/priorities");
    expect(await screen.findByText("No analysis yet")).toBeVisible();
  });
});

// Values from samples/product-analytics-sample.csv (Login active_users).
const loginUsers: LinkedMetricOut = {
  link_id: "link-1",
  metric_id: "m-1",
  metric_name: "active_users",
  dimension: "Login",
  expected_relation: "positive",
  points: [
    { date: "2026-11-01", value: 1200 },
    { date: "2026-11-15", value: 1150 },
    { date: "2026-12-01", value: 1080 },
  ],
  latest_on: "2026-12-01",
  latest_value: 1080,
  direction: "down",
  change: -0.105,
  share: 0.24,
  conflict:
    "Feedback is rising while active_users (Login) went from 1,200 on 1 Nov 2026 to 1,080 on 1 Dec 2026 (expected to move with demand).",
};
const metricList = {
  items: [
    {
      id: "m-1",
      name: "active_users",
      unit: null,
      observations: 11,
      dimensions: ["Checkout", "Export", "Login", "Search"],
      first_on: "2026-11-01",
      last_on: "2026-12-01",
    },
  ],
  next_cursor: null,
};

describe("usage metrics on Priorities and Insights (IMP-74)", () => {
  it("shows a linked metric with its trend and conflict, and links and unlinks", async () => {
    const linkedList = { ...list, items: [{ ...checkout, metrics: [loginUsers] }, darkMode] };
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/priorities`]: () => json(linkedList),
      [`${WS}/themes/theme-1`]: () => json(themeDetail),
      [`${WS}/metrics`]: () => json(metricList),
      [`${WS}/metric-links`]: () => json({ id: "link-2" }, 201),
      [`${WS}/metric-links/link-1`]: () => new Response(null, { status: 204 }),
    });
    await renderSignedIn("/priorities");
    const usage = await screen.findByRole("region", { name: "Usage metrics" });
    expect(within(usage).getByText("active_users · Login")).toBeVisible();
    expect(within(usage).getByRole("img", { name: /2026-11-15 1,150/ })).toBeInTheDocument();
    expect(within(usage).getByText(/Falling -10%/)).toBeVisible();
    expect(within(usage).getByText(/went from 1,200 on 1 Nov 2026 to 1,080/)).toBeVisible();
    expect(within(usage).getByText(/neither is chosen/)).toBeVisible();

    await userEvent.click(within(usage).getByRole("button", { name: "Link a metric" }));
    await userEvent.selectOptions(await within(usage).findByLabelText("Dimension"), "Export");
    await userEvent.selectOptions(within(usage).getByLabelText("Expected relation"), "negative");
    await userEvent.click(within(usage).getByRole("button", { name: "Link metric" }));
    await waitFor(() => {
      const post = fetchMock.mock.calls.find(
        ([u, init]) => requestPath(u) === `${WS}/metric-links` && init?.method === "POST",
      );
      expect(jsonBody(post?.[1])).toEqual({
        kind: "theme",
        item_id: "theme-1",
        metric_id: "m-1",
        dimension: "Export",
        expected_relation: "negative",
      });
    });
    await userEvent.click(
      within(usage).getByRole("button", { name: "Unlink active_users · Login" }),
    );
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([u, init]) =>
            requestPath(u) === `${WS}/metric-links/link-1` && init?.method === "DELETE",
        ),
      ).toBe(true);
    });
  });

  it("offers usage reach in the framework form, off by default", async () => {
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/priorities`]: () => json(list),
      [`${WS}/themes/theme-1`]: () => json(themeDetail),
      [`${WS}/metrics`]: () => json(metricList),
      [`${WS}/scoring`]: () =>
        json({ ...rice, usage_reach_metric_id: "m-1", usage_reach_metric_name: "active_users" }),
    });
    await renderSignedIn("/priorities");
    await userEvent.click(await screen.findByRole("button", { name: "Change framework" }));
    const select = screen.getByLabelText("Usage reach (optional)");
    expect(select).toHaveValue("");
    await userEvent.selectOptions(select, "m-1");
    await userEvent.click(screen.getByRole("button", { name: "Save framework" }));
    await waitFor(() => {
      const put = fetchMock.mock.calls.find(
        ([u, init]) => requestPath(u) === `${WS}/scoring` && init?.method === "PUT",
      );
      expect(jsonBody(put?.[1])).toEqual({ framework: "rice", usage_reach_metric_id: "m-1" });
    });
  });
});

describe("Priorities for one import (IMP-83)", () => {
  const scopes = [
    {
      id: "imp-2",
      original_filename: "march.csv",
      source_type: "review",
      created_at: "2026-12-01T10:00:00Z",
      records: 6,
    },
    {
      id: "imp-1",
      original_filename: "reviews.csv",
      source_type: "review",
      created_at: "2026-11-01T10:00:00Z",
      records: 34,
    },
  ];

  it("ranks on the import's records, says so, and explains an empty ranking", async () => {
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/insights/imports`]: () => json(scopes),
      [`${WS}/priorities`]: () => json({ ...list, import_id: "imp-2", items: [] }),
    });
    await renderSignedIn("/priorities?import=imp-2");
    expect(await screen.findByText("Nothing to prioritise in this import")).toBeVisible();
    await waitFor(() => {
      const notes = screen.getAllByRole("status").map((n) => n.textContent);
      expect(notes.some((t) => t.includes("Ranked on records from march.csv"))).toBe(true);
    });
    const urls = fetchMock.mock.calls.map(([u]) => (typeof u === "string" ? u : ""));
    expect(urls.some((u) => u.endsWith("/priorities?import_id=imp-2"))).toBe(true);
    expect(screen.getByLabelText("Import")).toHaveValue("imp-2");
  });
});
