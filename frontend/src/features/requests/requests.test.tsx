import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { ItemLinksOut, RecordOut, RequestDetailOut, RequestOut } from "@/lib/api/types";
import {
  apiError,
  healthyResponse,
  json,
  mockFetch,
  renderSignedIn,
  signedInMe,
  workspaceId,
} from "@/test/utils";

const WS = `/api/v1/workspaces/${workspaceId}`;

function group(id: string, title: string, over: Partial<RequestOut> = {}): RequestOut {
  return {
    id,
    title,
    asks: [
      { ask: title, n: 3 },
      { ask: `${title} please`, n: 1 },
    ],
    low_confidence: 0,
    evidence: [
      {
        record_id: `${id}-q1`,
        text: `I would love ${title.toLowerCase()}`,
        occurred_at: null,
        rating: null,
        source_type: "review",
        cited: false,
        phrase: null,
      },
    ],
    record_count: 4,
    known_customers: 0,
    unknown_identity_records: 4,
    identity_coverage: 0,
    share: 0.05,
    sentiment: { neutral: 4 },
    sources: { review: 4 },
    weekly: [],
    undated: 4,
    trend: "undated",
    ...over,
  };
}

const darkMode = group("g1", "Dark mode", { record_count: 9 });
const export_ = group("g2", "Export to Excel", {
  record_count: 5,
  sources: { review: 3, ticket: 2 },
});
const offline = group("g3", "Offline mode", { record_count: 7 });
const groups = [darkMode, export_, offline];

const links: ItemLinksOut = {
  priority: { rank: 1, of: 6, score: 88 },
  prds: [],
  roadmap: { id: "rm-1", name: "Q1 roadmap", lane: "next" },
};

const record: RecordOut = {
  id: "r1",
  text: "Please add an Excel export",
  source_type: "ticket",
  occurred_at: null,
  rating: null,
  category: "feature_request",
  sentiment: "neutral",
};

function detail(source: RequestOut, withLinks?: ItemLinksOut): RequestDetailOut {
  return { ...source, links: withLinks ?? { priority: null, prds: [], roadmap: null } };
}

type Handlers = Parameters<typeof mockFetch>[0];

function handlers(over: Handlers = {}): Handlers {
  return {
    "/api/v1/health": () => json(healthyResponse),
    [`${WS}/requests`]: () => json({ items: groups, next_cursor: null }),
    [`${WS}/priorities`]: () =>
      json({
        run_id: "run-1",
        run_finished_at: null,
        default_effort_weeks: 2,
        items: [{ kind: "request", id: "g2", rank: 1 }],
      }),
    [`${WS}/requests/g1`]: () => json(detail(darkMode)),
    [`${WS}/requests/g2`]: () => json(detail(export_, links)),
    [`${WS}/requests/g3`]: () => json(detail(offline)),
    [`${WS}/feedback`]: () => json({ items: [record], next_cursor: null }),
    ...over,
  };
}

const titles = () =>
  within(screen.getByRole("region", { name: "Request groups" }))
    .getAllByRole("heading", { level: 3 })
    .map((h) => h.textContent)
    .filter((t) => groups.some((g) => g.title === t));

describe("Requests (IMP-62)", () => {
  it("lists every group, sorted by asks, sources or priority, and searchable", async () => {
    mockFetch(handlers());
    await renderSignedIn("/requests");
    await screen.findByRole("region", { name: "Request groups" });
    expect(titles()).toEqual(["Dark mode", "Offline mode", "Export to Excel"]);
    expect(
      screen.getByText(/Customer reviews 3, Support tickets 2 · Priority rank 1/),
    ).toBeVisible();
    await userEvent.selectOptions(screen.getByLabelText("Sort by"), "sources");
    expect(titles()[0]).toBe("Export to Excel");
    await userEvent.selectOptions(screen.getByLabelText("Sort by"), "priority");
    expect(titles()).toEqual(["Export to Excel", "Dark mode", "Offline mode"]);
    await userEvent.type(screen.getByLabelText("Search requests"), "please");
    expect(titles()).toHaveLength(3); // asks are searched too
    await userEvent.clear(screen.getByLabelText("Search requests"));
    await userEvent.type(screen.getByLabelText("Search requests"), "offline");
    expect(titles()).toEqual(["Offline mode"]);
    expect(screen.getByText("1 of 3 groups")).toBeVisible();
    await userEvent.type(screen.getByLabelText("Search requests"), " xyz");
    expect(screen.getByText(/No request groups match/)).toBeVisible();
  });

  it("opens a group to its asks, quotes, priority, roadmap lane and records", async () => {
    mockFetch(handlers());
    await renderSignedIn("/requests");
    const table = await screen.findByRole("region", { name: "Request groups" });
    const row = within(table).getByRole("heading", { name: "Export to Excel" }).closest("li");
    if (!row) throw new Error("no row");
    await userEvent.click(within(row).getByRole("button", { name: "Show requests" }));
    const asks = within(row).getByRole("list", { name: "Asks in this group" });
    expect(within(asks).getByText("“Export to Excel please”")).toBeVisible();
    expect(await within(row).findByText("I would love export to excel")).toBeVisible();
    expect(await within(row).findByRole("link", { name: /Rank 1 of 6/ })).toHaveAttribute(
      "href",
      "/priorities?item=g2",
    );
    expect(within(row).getByRole("link", { name: /Next on “Q1 roadmap”/ })).toBeVisible();
    expect(within(row).getByText("No PRD yet.")).toBeVisible();
    const records = await within(row).findByRole("list", { name: "Linked records" });
    expect(within(records).getByText("Please add an Excel export")).toBeVisible();
  });

  it("draws a long list a page at a time, and always the linked group", async () => {
    const many = Array.from({ length: 120 }, (_, i) =>
      group(`m${String(i)}`, `Ask ${String(i + 1)}`, { record_count: 200 - i }),
    );
    mockFetch(handlers({ [`${WS}/requests`]: () => json({ items: many, next_cursor: null }) }));
    const view = await renderSignedIn("/requests");
    expect(await screen.findByText("50 of 120 shown")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Ask 51" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Show 50 more" }));
    expect(screen.getByRole("heading", { name: "Ask 100" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Show 20 more" }));
    expect(screen.getByRole("heading", { name: "Ask 120" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Show \d+ more/ })).toBeNull();
    view.unmount();

    await renderSignedIn("/requests?group=m79");
    expect(await screen.findByRole("heading", { name: "Ask 80" })).toBeInTheDocument();
    expect(screen.getByText("80 of 120 shown")).toBeInTheDocument();
  });

  it("opens the group a link names (?group=, from the Assistant)", async () => {
    mockFetch(handlers());
    await renderSignedIn("/requests?group=g2");
    const table = await screen.findByRole("region", { name: "Request groups" });
    const row = within(table).getByRole("heading", { name: "Export to Excel" }).closest("li");
    if (!row) throw new Error("no row");
    expect(within(row).getByRole("list", { name: "Asks in this group" })).toBeVisible();
  });

  it("gives Viewers the same page without the PRD button", async () => {
    mockFetch(
      handlers({
        "/api/v1/auth/me": () =>
          json({ ...signedInMe, memberships: [{ ...signedInMe.memberships[0], role: "viewer" }] }),
      }),
    );
    await renderSignedIn("/requests");
    const table = await screen.findByRole("region", { name: "Request groups" });
    const [first] = within(table).getAllByRole("button", { name: "Show requests" });
    if (!first) throw new Error("no group rows");
    await userEvent.click(first);
    await waitFor(() => {
      expect(within(table).getByRole("list", { name: "Linked records" })).toBeVisible();
    });
    expect(screen.queryByRole("button", { name: /Generate PRD/ })).toBeNull();
  });

  it("explains no analysis, no requests and a failure", async () => {
    mockFetch(
      handlers({
        [`${WS}/requests`]: () => json({ items: [], next_cursor: null }),
        [`${WS}/priorities`]: () =>
          json({ run_id: null, run_finished_at: null, default_effort_weeks: 2, items: [] }),
      }),
    );
    const first = await renderSignedIn("/requests");
    expect(await screen.findByText("No analysis yet")).toBeVisible();
    first.unmount();

    mockFetch(handlers({ [`${WS}/requests`]: () => json({ items: [], next_cursor: null }) }));
    const second = await renderSignedIn("/requests");
    expect(await screen.findByText("No feature requests in this analysis")).toBeVisible();
    second.unmount();

    mockFetch(handlers({ [`${WS}/requests`]: () => apiError(500, "internal_error", "Broken") }));
    await renderSignedIn("/requests");
    expect(await screen.findByText("Requests could not load")).toBeVisible();
  });
});

/** The scope statement, among the page's other status lines. */
function scopeNote(text: RegExp) {
  return screen.findByText(
    (_content, el) => el?.getAttribute("role") === "status" && text.test(el.textContent),
  );
}

describe("Requests for one import (IMP-83)", () => {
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

  it("asks for the import's groups and ranks, says so, and goes back to all", async () => {
    const fetchMock = mockFetch(
      handlers({
        [`${WS}/insights/imports`]: () => json(scopes),
        [`${WS}/requests`]: () => json({ items: [darkMode], next_cursor: null }),
      }),
    );
    await renderSignedIn("/requests?import=imp-2");
    expect(await scopeNote(/Counting records from march\.csv · .* only\./)).toBeVisible();
    const urls = () => fetchMock.mock.calls.map(([u]) => (typeof u === "string" ? u : ""));
    expect(urls().some((u) => u.endsWith("/requests?import_id=imp-2"))).toBe(true);
    expect(urls().some((u) => u.endsWith("/priorities?import_id=imp-2"))).toBe(true);
    await userEvent.click(screen.getByRole("button", { name: "Show all imports" }));
    await waitFor(() => {
      expect(screen.getByLabelText("Import")).toHaveValue("");
    });
    expect(urls().some((u) => u.endsWith("/requests"))).toBe(true);
  });

  it("explains an import with no requests", async () => {
    mockFetch(
      handlers({
        [`${WS}/insights/imports`]: () => json(scopes),
        [`${WS}/requests`]: () => json({ items: [], next_cursor: null }),
      }),
    );
    await renderSignedIn("/requests?import=imp-2");
    expect(await screen.findByText("No feature requests in this import")).toBeVisible();
  });
});
