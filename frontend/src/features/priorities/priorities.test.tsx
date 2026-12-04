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
import type { PrioritiesOut, PriorityOut } from "@/lib/api/types";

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
    carried_over: false,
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

const list: PrioritiesOut = {
  run_id: "run-1",
  run_finished_at: "2026-11-27T09:02:00Z",
  default_effort_weeks: 2,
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
