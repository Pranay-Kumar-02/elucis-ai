import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeAll, describe, expect, it } from "vitest";

import type { ChangeOut } from "@/lib/api/types";
import {
  apiError,
  healthyResponse,
  json,
  mockFetch,
  renderSignedIn,
  requestPath,
  workspaceId,
} from "@/test/utils";

beforeAll(async () => {
  await import("@/features/dashboard/DashboardPage");
}, 30_000);

const WS = `/api/v1/workspaces/${workspaceId}`;
const CHANGES = `${WS}/insights/changes`;

const run = {
  id: "run-2",
  status: "succeeded",
  is_current: true,
  created_at: "2026-12-22T09:00:00Z",
  started_at: "2026-12-22T09:00:01Z",
  finished_at: "2026-12-22T09:02:00Z",
  job_id: "job-2",
  step: null,
  progress: null,
  config: {},
  report: null,
  error: null,
};

function change(over: Partial<ChangeOut>): ChangeOut {
  return {
    kind: "theme",
    status: "steady",
    id: "t-new",
    previous_id: "t-old",
    name: "Login loops",
    previous_name: "Login loops",
    records: 40,
    previous_records: 40,
    share: 0.1,
    previous_share: 0.1,
    significant: false,
    pain_point: false,
    matched_by: "same",
    ...over,
  };
}

const previous = { id: "run-1", finished_at: "2026-12-20T10:00:00Z" };

function mocks(changes: () => Response) {
  return mockFetch({
    "/api/v1/health": () => json(healthyResponse),
    [`${WS}/analysis`]: () =>
      json({
        analysable_records: 400,
        records_since_last_run: 0,
        current_run: run,
        latest_run: run,
      }),
    [CHANGES]: changes,
  });
}

describe("since the last analysis (IMP-87)", () => {
  it("lists changes beyond run-to-run variation and counts the rest", async () => {
    mocks(() =>
      json({
        run: { id: "run-2", finished_at: run.finished_at },
        previous,
        themes: [
          change({
            status: "new",
            id: "t-9",
            previous_id: null,
            name: "Checkout crashes",
            previous_name: null,
            records: 30,
            previous_records: 0,
            share: 0.075,
            previous_share: 0,
            significant: true,
            pain_point: true,
            matched_by: null,
          }),
          change({}),
          change({ status: "growing", id: "t-2", records: 44, previous_records: 40 }),
        ],
        requests: [
          change({
            kind: "request",
            status: "gone",
            id: null,
            previous_id: "g-1",
            name: "Dark mode",
            previous_name: "Dark mode",
            records: 0,
            previous_records: 12,
            significant: true,
            matched_by: null,
          }),
        ],
      }),
    );
    await renderSignedIn("/");
    const panel = await screen.findByRole("region", { name: "Since the last analysis" });
    const list = await within(panel).findByRole("list", { name: "Changes" });
    const rows = within(list).getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    const [first, second] = rows as [HTMLElement, HTMLElement];
    expect(rows[0]).toHaveTextContent("New");
    expect(rows[0]).toHaveTextContent("Pain point");
    expect(rows[0]).toHaveTextContent("0 → 30 records");
    expect(within(first).getByRole("link", { name: "Checkout crashes" })).toHaveAttribute(
      "href",
      "/themes?theme=t-9",
    );
    // A gone group belongs to the older run only: named, not linked.
    expect(rows[1]).toHaveTextContent("Gone");
    expect(within(second).queryByRole("link")).toBeNull();
    expect(panel).toHaveTextContent("1 unchanged · 1 smaller change within run-to-run variation");
  });

  it("says so when this is the first analysis", async () => {
    mocks(() =>
      json({ run: { id: "run-2", finished_at: null }, previous: null, themes: [], requests: [] }),
    );
    await renderSignedIn("/");
    expect(await screen.findByText(/This is the first analysis/)).toBeInTheDocument();
  });

  it("says nothing changed when every difference is small", async () => {
    mocks(() => json({ run: previous, previous, themes: [change({})], requests: [] }));
    await renderSignedIn("/");
    expect(await screen.findByText(/No theme or request group changed/)).toBeInTheDocument();
  });

  it("shows the first six and the rest on request", async () => {
    const many = Array.from({ length: 8 }, (_, i) =>
      change({
        status: "growing",
        id: `t-${String(i)}`,
        name: `Theme ${String(i)}`,
        significant: true,
      }),
    );
    mocks(() => json({ run: previous, previous, themes: many, requests: [] }));
    await renderSignedIn("/");
    const list = await screen.findByRole("list", { name: "Changes" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(6);
    await userEvent.click(screen.getByRole("button", { name: "Show all 8" }));
    expect(within(list).getAllByRole("listitem")).toHaveLength(8);
  });

  it("offers a retry when the comparison fails", async () => {
    let calls = 0;
    const fetchMock = mocks(() => {
      calls += 1;
      return calls === 1
        ? apiError(500, "internal_error", "Something went wrong.")
        : json({ run: previous, previous, themes: [], requests: [] });
    });
    await renderSignedIn("/");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("didn’t load");
    await userEvent.click(within(alert).getByRole("button", { name: "Try again" }));
    await waitFor(() => {
      expect(fetchMock.mock.calls.filter(([u]) => requestPath(u) === CHANGES)).toHaveLength(2);
    });
    expect(await screen.findByText(/No theme or request group changed/)).toBeInTheDocument();
  });
});
