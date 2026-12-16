import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { MetricOut, ReleaseOut, SeriesOut } from "@/lib/api/types";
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

const WS = `/api/v1/workspaces/${workspaceId}`;

// Values from samples/product-analytics-sample.csv: Export has no row on 15 Nov.
const activeUsers: MetricOut = {
  id: "m-1",
  name: "active_users",
  unit: null,
  observations: 11,
  dimensions: ["Checkout", "Export", "Login", "Search"],
  first_on: "2026-11-01",
  last_on: "2026-12-01",
};
const dropOff: MetricOut = { ...activeUsers, id: "m-2", name: "drop_off_rate", observations: 9 };
const dates = ["2026-11-01", "2026-11-15", "2026-12-01"];
const points = (values: (number | null)[]) =>
  values.map((value, i) => ({ date: dates[i] ?? "", value }));
const release: ReleaseOut = {
  id: "r-1",
  version: "2.4.0",
  released_on: "2026-11-15",
  notes: "New export flow",
  created_at: "2026-11-15T09:00:00Z",
};
const series: SeriesOut = {
  metric: activeUsers,
  dates,
  series: [
    { dimension: "Checkout", points: points([900, 870, 820]), missing: 0 },
    { dimension: "Export", points: points([820, null, 1080]), missing: 1 },
    { dimension: "Login", points: points([1200, 1150, 1080]), missing: 0 },
    { dimension: "Search", points: points([1500, 1560, 1610]), missing: 0 },
  ],
  releases: [release],
  missing_points: 1,
};

type Handlers = Parameters<typeof mockFetch>[0];

function handlers(over: Handlers = {}): Handlers {
  return {
    "/api/v1/health": () => json(healthyResponse),
    [`${WS}/metrics`]: () => json({ items: [activeUsers, dropOff], next_cursor: null }),
    [`${WS}/metrics/m-1/series`]: () => json(series),
    [`${WS}/releases`]: () => json({ items: [release], next_cursor: null }),
    ...over,
  };
}

describe("Metrics (IMP-73)", () => {
  it("charts each dimension with gaps left as gaps and releases marked", async () => {
    mockFetch(handlers());
    await renderSignedIn("/metrics");
    const chart = await screen.findByRole("img", { name: /active_users/ });
    // The missing Export value is named "no data", never filled in.
    expect(chart).toHaveAccessibleName(
      /Export 2026-11-01 820, 2026-11-15 no data, 2026-12-01 1,080/,
    );
    // Export's two values are not joined by a line across the gap; the others are.
    const lines = chart.querySelectorAll("polyline");
    expect(lines).toHaveLength(3);
    expect(
      within(screen.getByRole("list", { name: "Legend" })).getAllByRole("listitem"),
    ).toHaveLength(4);
    expect(within(chart).getByText("2.4.0")).toBeInTheDocument();
    expect(screen.getByText(/1 missing value is shown as a break in the line/)).toBeVisible();

    await userEvent.click(screen.getByRole("button", { name: "Show table" }));
    const table = screen.getByRole("table");
    expect(within(table).getAllByText("No data")).toHaveLength(1);
    expect(within(table).getAllByText("1,080")).toHaveLength(2);
  });

  it("explains how to add metrics when none are imported", async () => {
    mockFetch(
      handlers({
        [`${WS}/metrics`]: () => json({ items: [], next_cursor: null }),
        [`${WS}/releases`]: () => json({ items: [], next_cursor: null }),
      }),
    );
    await renderSignedIn("/metrics");
    expect(await screen.findByText("No product metrics yet")).toBeVisible();
    expect(screen.getByRole("link", { name: "Import metrics" })).toHaveAttribute(
      "href",
      "/imports",
    );
    expect(await screen.findByText("No releases registered yet.")).toBeVisible();
  });

  it("lets an Editor register a release and hides the form from a Viewer", async () => {
    const fetchMock = mockFetch(
      handlers({
        [`${WS}/releases`]: (_p, init) =>
          init?.method === "POST"
            ? json({ ...release, id: "r-2", version: "2.5.0", released_on: "2026-12-01" }, 201)
            : json({ items: [release], next_cursor: null }),
      }),
    );
    await renderSignedIn("/metrics");
    await userEvent.type(await screen.findByLabelText("Version"), "2.5.0");
    await userEvent.type(screen.getByLabelText("Release date"), "2026-12-01");
    await userEvent.click(screen.getByRole("button", { name: "Register release" }));
    await waitFor(() => {
      const post = fetchMock.mock.calls.find(
        ([u, init]) => requestPath(u) === `${WS}/releases` && init?.method === "POST",
      );
      expect(jsonBody(post?.[1])).toEqual({
        version: "2.5.0",
        released_on: "2026-12-01",
        notes: null,
      });
    });
  });

  it("is read-only for a Viewer", async () => {
    const viewer = {
      ...signedInMe,
      memberships: [{ ...signedInMe.memberships[0], role: "viewer" }],
    };
    mockFetch(handlers({ "/api/v1/auth/me": () => json(viewer) }));
    await renderSignedIn("/metrics");
    expect(await screen.findByText("2.4.0", { selector: "p *, p" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Register release" })).toBeNull();
  });

  it("reports a metric import as received = imported + rejected + kept", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/imports/import-1`]: () =>
        json({
          id: "import-1",
          source_type: "metrics",
          status: "succeeded",
          original_filename: "product-analytics-sample.csv",
          source_file_id: "file-1",
          submitted_by: "u",
          created_at: "2026-12-14T09:00:00Z",
          started_at: "2026-12-14T09:00:01Z",
          finished_at: "2026-12-14T09:00:02Z",
          job_id: "job-1",
          progress: null,
          error: null,
          report: {
            received: 20,
            imported: 2,
            rejected: 0,
            duplicates: 0,
            filtered: {},
            failed: 0,
            kept_existing: 18,
            replaced: 1,
            metrics: 2,
            reconciled: true,
            flags: {},
            pii_masked: {},
            date_range: { from: "2026-11-01", to: "2026-12-01" },
            not_checked: [],
          },
        }),
      [`${WS}/imports/import-1/errors`]: () => json({ items: [], next_cursor: null }),
    });
    await renderSignedIn("/imports/import-1");
    expect(await screen.findByText("Every row is accounted for")).toBeVisible();
    expect(
      screen.getByText(/20 received = 2 imported \+ 0 rejected \+ 18 kept stored value/),
    ).toBeVisible();
    expect(screen.getByText(/1 of the imported rows replaced a stored value/)).toBeVisible();
    for (const link of screen.getAllByRole("link", { name: "Open Metrics" })) {
      expect(link).toHaveAttribute("href", "/metrics");
    }
    expect(screen.queryByRole("link", { name: /Analyse on the dashboard/ })).toBeNull();
    expect(screen.queryByRole("option", { name: "Personal data masking" })).toBeNull();
  });
});
