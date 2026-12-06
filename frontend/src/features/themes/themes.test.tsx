import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { ItemLinksOut, RecordOut, ThemeDetailOut, ThemeOut } from "@/lib/api/types";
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

function theme(id: string, name: string, over: Partial<ThemeOut> = {}): ThemeOut {
  return {
    id,
    name,
    description: `About ${name.toLowerCase()}`,
    pain_point: false,
    pain_share: 0.2,
    vocal_flag: null,
    categories: { praise: 10 },
    evidence: [
      {
        record_id: `${id}-q1`,
        text: `The ${name.toLowerCase()} part is what I mean`,
        occurred_at: "2026-10-01T10:00:00Z",
        rating: 2,
        source_type: "review",
        cited: true,
        phrase: name.toLowerCase(),
      },
    ],
    record_count: 10,
    known_customers: 0,
    unknown_identity_records: 10,
    identity_coverage: 0,
    share: 0.1,
    sentiment: { negative: 2 },
    sources: { review: 10 },
    weekly: [{ week: "2026-W40", start: "2026-09-28", n: 10 }],
    undated: 0,
    trend: "flat",
    ...over,
  };
}

const onboarding = theme("t1", "Onboarding praise", { record_count: 30, trend: "down" });
const checkout = theme("t2", "Checkout freezes", {
  record_count: 12,
  pain_point: true,
  pain_share: 0.9,
  trend: "up",
});
const exports = theme("t3", "Slow exports", {
  record_count: 20,
  pain_point: true,
  pain_share: 0.6,
});
const themes = [onboarding, checkout, exports];

const links: ItemLinksOut = {
  priority: { rank: 2, of: 9, score: 140 },
  prds: [{ id: "doc-1", title: "Fix checkout freezes", status: "draft" }],
  roadmap: { id: "rm-1", name: "Q1 roadmap", lane: "now" },
};

function record(n: number): RecordOut {
  return {
    id: `r${String(n)}`,
    text: `Checkout froze again, report ${String(n)}`,
    source_type: "review",
    occurred_at: "2026-10-02T10:00:00Z",
    rating: 1,
    category: "bug_report",
    sentiment: "negative",
  };
}

function detail(source: ThemeOut, withLinks: ItemLinksOut | null = null): ThemeDetailOut {
  return { ...source, links: withLinks ?? { priority: null, prds: [], roadmap: null } };
}

type Handlers = Parameters<typeof mockFetch>[0];

const urlOf = (input: RequestInfo | URL) =>
  typeof input === "string" ? input : input instanceof URL ? input.href : input.url;

/** The URL of the request being answered (handlers only see its path). */
let current: () => string = () => "";

function serve(over: Handlers = {}) {
  const fetch = mockFetch(handlers(over));
  current = () => {
    const call = fetch.mock.lastCall;
    return call ? urlOf(call[0]) : "";
  };
  return fetch;
}

function handlers(over: Handlers = {}): Handlers {
  return {
    "/api/v1/health": () => json(healthyResponse),
    [`${WS}/themes`]: () => json({ items: themes, next_cursor: null }),
    [`${WS}/priorities`]: () =>
      json({ run_id: "run-1", run_finished_at: null, default_effort_weeks: 2, items: [] }),
    [`${WS}/themes/t1`]: () => json(detail(onboarding)),
    [`${WS}/themes/t2`]: () => json(detail(checkout, links)),
    [`${WS}/themes/t3`]: () => json(detail(exports)),
    [`${WS}/feedback`]: () =>
      json(
        current().includes("cursor=")
          ? { items: [record(3)], next_cursor: null }
          : { items: [record(1), record(2)], next_cursor: "2" },
      ),
    ...over,
  };
}

const tabNames = () =>
  within(screen.getByRole("tablist", { name: "Themes" }))
    .getAllByRole("tab")
    .map((t) => t.textContent);

describe("Themes (IMP-61)", () => {
  it("lists every theme, sorted and searchable", async () => {
    serve();
    await renderSignedIn("/themes");
    await screen.findByRole("tablist", { name: "Themes" });
    expect(tabNames()).toEqual([
      expect.stringContaining("Onboarding praise"),
      expect.stringContaining("Slow exports"),
      expect.stringContaining("Checkout freezes"),
    ]);
    await userEvent.selectOptions(screen.getByLabelText("Sort by"), "severity");
    expect(tabNames()).toEqual([
      expect.stringContaining("Checkout freezes"),
      expect.stringContaining("Slow exports"),
      expect.stringContaining("Onboarding praise"),
    ]);
    expect(screen.getByText("Ranked by pain-point severity")).toBeVisible();
    await userEvent.selectOptions(screen.getByLabelText("Sort by"), "trend");
    expect(tabNames()[0]).toContain("Checkout freezes");
    await userEvent.type(screen.getByLabelText("Search themes"), "export");
    expect(tabNames()).toEqual([expect.stringContaining("Slow exports")]);
    expect(screen.getByText("1 of 3 themes")).toBeVisible();
    await userEvent.clear(screen.getByLabelText("Search themes"));
    await userEvent.type(screen.getByLabelText("Search themes"), "nothing like it");
    expect(screen.getByText("No themes match")).toBeVisible();
  });

  it("opens a theme to its quotes, priority, PRD, roadmap lane and records", async () => {
    const fetch = serve();
    await renderSignedIn("/themes");
    await screen.findByRole("tablist", { name: "Themes" });
    await userEvent.click(screen.getByRole("tab", { name: /Checkout freezes/ }));
    const panel = screen.getByRole("tabpanel");
    expect(within(panel).getByText("About checkout freezes")).toBeVisible();
    expect(within(panel).getByText("checkout freezes", { selector: "mark" })).toBeVisible();
    expect(await within(panel).findByRole("link", { name: /Rank 2 of 9/ })).toHaveAttribute(
      "href",
      "/priorities?item=t2",
    );
    expect(within(panel).getByRole("link", { name: "Fix checkout freezes" })).toHaveAttribute(
      "href",
      "/prds/doc-1",
    );
    expect(within(panel).getByRole("link", { name: /Now on “Q1 roadmap”/ })).toBeVisible();
    const records = await within(panel).findByRole("list", { name: "Linked records" });
    expect(within(records).getAllByRole("button")).toHaveLength(2);
    await userEvent.click(within(panel).getByRole("button", { name: /Show more records/ }));
    await waitFor(() => {
      expect(within(records).getAllByRole("button")).toHaveLength(3);
    });
    const urls = fetch.mock.calls.map(([input]) => urlOf(input));
    expect(urls.some((u) => u.includes("theme_id=t2") && u.includes("cursor=2"))).toBe(true);
  });

  it("opens the theme a link names (?theme=, from the Assistant)", async () => {
    serve();
    await renderSignedIn("/themes?theme=t3");
    await screen.findByRole("tablist", { name: "Themes" });
    expect(screen.getByRole("tab", { name: /Slow exports/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("says when a theme is not ranked and has no PRD or roadmap place", async () => {
    serve();
    await renderSignedIn("/themes");
    const panel = await screen.findByRole("tabpanel");
    expect(
      await within(panel).findByText("Not ranked: only pain points are scored on Priorities."),
    ).toBeVisible();
    expect(within(panel).getByText("No PRD yet.")).toBeVisible();
    expect(within(panel).getByText("Not on a roadmap.")).toBeVisible();
  });

  it("gives Viewers the same pages without the PRD button", async () => {
    serve({
      "/api/v1/auth/me": () =>
        json({ ...signedInMe, memberships: [{ ...signedInMe.memberships[0], role: "viewer" }] }),
    });
    await renderSignedIn("/themes");
    await userEvent.click(await screen.findByRole("tab", { name: /Checkout freezes/ }));
    expect(await screen.findByRole("link", { name: /Rank 2 of 9/ })).toBeVisible();
    expect(screen.queryByRole("button", { name: /Generate PRD/ })).toBeNull();
  });

  it("explains an empty workspace, an empty analysis and a failure", async () => {
    serve({
      [`${WS}/themes`]: () => json({ items: [], next_cursor: null }),
      [`${WS}/priorities`]: () =>
        json({ run_id: null, run_finished_at: null, default_effort_weeks: 2, items: [] }),
    });
    const first = await renderSignedIn("/themes");
    expect(await screen.findByText("No analysis yet")).toBeVisible();
    first.unmount();

    serve({ [`${WS}/themes`]: () => json({ items: [], next_cursor: null }) });
    const second = await renderSignedIn("/themes");
    expect(await screen.findByText("No themes in this analysis")).toBeVisible();
    second.unmount();

    serve({ [`${WS}/themes`]: () => apiError(500, "internal_error", "Broken") });
    await renderSignedIn("/themes");
    expect(await screen.findByText("Themes could not load")).toBeVisible();
  });
});
