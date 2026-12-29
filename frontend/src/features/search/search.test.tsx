import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeAll, describe, expect, it } from "vitest";

import type { SearchOut } from "@/lib/api/types";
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
  await import("@/features/search/SearchPage");
}, 30_000);

const SEARCH = `/api/v1/workspaces/${workspaceId}/search`;

const results: SearchOut = {
  query: "pasword reset",
  corrected: "password reset",
  run_id: "run-1",
  themes: [
    {
      id: "t-1",
      title: "Password reset emails never arrive",
      match: "close",
      matched_in: "name",
      records: 42,
      pain_point: true,
      status: null,
    },
  ],
  requests: [
    {
      id: "g-1",
      title: "Reset by text message",
      match: "exact",
      matched_in: "details",
      records: 6,
      pain_point: null,
      status: null,
    },
  ],
  prds: [
    {
      id: "d-1",
      title: "Reliable password reset",
      match: "close",
      matched_in: "name",
      records: null,
      pain_point: null,
      status: "draft",
    },
  ],
  records: [
    {
      id: "r-1",
      snippet: "I asked for a password reset three times and got nothing",
      source_type: "review",
      occurred_at: "2026-12-01T10:00:00Z",
      theme: { id: "t-1", name: "Password reset emails never arrive" },
    },
  ],
  records_total: 31,
};

const empty: SearchOut = {
  ...results,
  query: "zebra",
  corrected: null,
  themes: [],
  requests: [],
  prds: [],
  records: [],
  records_total: 0,
};

function queries(fetchMock: ReturnType<typeof mockFetch>): string[] {
  return fetchMock.mock.calls
    .map(([u]) => (typeof u === "string" ? u : u instanceof URL ? u.href : u.url))
    .filter((u) => requestPath(u) === SEARCH)
    .map((u) => new URL(u, "http://x").searchParams.get("q") ?? "");
}

describe("global search (IMP-88)", () => {
  it("searches from the top bar and shows every kind of result with its link", async () => {
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [SEARCH]: () => json(results),
    });
    await renderSignedIn("/insights");
    const box = await screen.findByRole("searchbox", { name: "Search this workspace" });
    await userEvent.type(box, "pasword reset{Enter}");

    expect(await screen.findByRole("heading", { name: "Search" })).toBeInTheDocument();
    // The page can show its heading a moment before it sends the request.
    await waitFor(() => {
      expect(queries(fetchMock)).toContain("pasword reset");
    });
    const themes = await screen.findByRole("region", { name: "Themes" });
    expect(within(themes).getByRole("link", { name: /Password reset emails/ })).toHaveAttribute(
      "href",
      "/themes?theme=t-1",
    );
    expect(themes).toHaveTextContent("near spelling");
    expect(themes).toHaveTextContent("Pain point");
    expect(themes).toHaveTextContent("42 records");
    const groups = screen.getByRole("region", { name: "Request groups" });
    expect(within(groups).getByRole("link")).toHaveAttribute("href", "/requests?group=g-1");
    expect(groups).toHaveTextContent("matched in its asks");
    const prds = screen.getByRole("region", { name: "PRDs" });
    expect(within(prds).getByRole("link")).toHaveAttribute("href", "/prds/d-1");
    expect(prds).toHaveTextContent("Draft");

    const records = screen.getByRole("region", { name: "Records" });
    expect(records).toHaveTextContent("31 match; the 1 newest are shown.");
    expect(records).toHaveTextContent("Searched records for “password reset”");
    expect(within(records).getByText("password", { selector: "mark" })).toBeInTheDocument();
  });

  it("asks for a word first and says when nothing matches", async () => {
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [SEARCH]: () => json(empty),
    });
    await renderSignedIn("/search");
    expect(await screen.findByText("Find anything in this workspace")).toBeInTheDocument();
    expect(queries(fetchMock)).toHaveLength(0);
    // The top bar's box is not repeated on the page that has its own.
    expect(screen.getAllByRole("searchbox")).toHaveLength(1);

    await userEvent.type(screen.getByRole("searchbox"), "zebra");
    expect(await screen.findByText("Nothing matches “zebra”")).toBeInTheDocument();
    expect(queries(fetchMock)).toEqual(["zebra"]); // debounced: one request for the word
  });

  it("opens a record from its result", async () => {
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [SEARCH]: () => json(results),
      [`/api/v1/workspaces/${workspaceId}/feedback/r-1`]: () =>
        apiError(404, "not_found", "Not found."),
    });
    await renderSignedIn("/search?q=pasword%20reset");
    await userEvent.click(await screen.findByRole("button", { name: "Open record" }));
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([u]) => requestPath(u).endsWith("/feedback/r-1"))).toBe(
        true,
      );
    });
  });

  it("offers a retry when the search fails", async () => {
    let calls = 0;
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [SEARCH]: () => {
        calls += 1;
        return calls === 1 ? apiError(500, "internal_error", "Something went wrong.") : json(empty);
      },
    });
    await renderSignedIn("/search?q=zebra");
    expect(await screen.findByText("The search didn’t finish")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(await screen.findByText("Nothing matches “zebra”")).toBeInTheDocument();
  });
});
