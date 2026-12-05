import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { DocumentDetailOut } from "@/lib/api/types";
import {
  healthyResponse,
  json,
  jsonBody,
  mockFetch,
  renderSignedIn,
  workspaceId,
} from "@/test/utils";

const WS = `/api/v1/workspaces/${workspaceId}`;
const DOC = "d0c00000-0000-4000-8000-000000000001";

const doc: DocumentDetailOut = {
  id: DOC,
  title: "Reliable checkout",
  status: "draft",
  source_kind: "theme",
  source_title: "Checkout freezes during payment",
  source_in_current_run: true,
  current_version: 1,
  issues: 1,
  created_at: "2026-12-04T10:00:00Z",
  updated_at: "2026-12-04T10:01:00Z",
  sections: [
    { key: "problem", title: "Problem", markdown: "- Checkout freezes when paying. [E1]" },
    { key: "evidence", title: "Evidence", markdown: "- The spinner never stops. [E1] [E9]" },
    { key: "users_affected", title: "Users affected", markdown: "Mobile customers." },
    { key: "goals", title: "Goals", markdown: "- Payments complete." },
    { key: "requirements", title: "Requirements", markdown: "- Fail with a reason." },
    { key: "success_metrics", title: "Success metrics", markdown: "- Fewer reports." },
    { key: "open_questions", title: "Open questions", markdown: "- Which cards fail?" },
  ],
  issues_list: [
    { section: "evidence", kind: "unknown_citation", detail: "[E9] names no evidence record" },
  ],
  evidence: [
    {
      code: "E1",
      record_id: "7f3c0000-0000-4000-8000-000000000000",
      text: "Checkout spins forever after I tap Pay. Email me at [EMAIL]",
      source_type: "review",
      occurred_at: "2026-10-02T00:00:00Z",
    },
  ],
  facts: ["Supporting records: 12 (reviews: 12)"],
  model: "qwen3:4b",
  prompt_version: "1.0.0",
  change_note: "Generated",
};

describe("PRDs (IMP-51)", () => {
  it("lists drafts with their status and citation flags", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/documents`]: () =>
        json({
          items: [
            doc,
            {
              ...doc,
              id: "d2",
              title: "Dark mode",
              status: "generating",
              issues: 0,
              source_in_current_run: false,
            },
          ],
          next_cursor: null,
        }),
    });
    await renderSignedIn("/prds");
    const first = await screen.findByRole("link", { name: /Reliable checkout/ });
    expect(first).toHaveAttribute("href", `/prds/${DOC}`);
    expect(within(first).getByText("1 citation flag")).toBeVisible();
    expect(within(first).queryByText("Not in the latest analysis")).toBeNull();
    const second = screen.getByRole("link", { name: /Dark mode/ });
    expect(within(second).getByText("Writing…")).toBeVisible();
    // Its pain point left the latest analysis: said plainly, the PRD stays.
    expect(within(second).getByText("Not in the latest analysis")).toBeVisible();
  });

  it("shows the draft with evidence chips, flags unknown markers and exports Markdown", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/documents/${DOC}`]: () => json(doc),
    });
    await renderSignedIn(`/prds/${DOC}`);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Reliable checkout" }),
    ).toBeVisible();
    expect(screen.getByText("1 citation flag")).toBeVisible();
    expect(screen.getByText("Evidence: [E9] names no evidence record")).toBeVisible();
    expect(screen.getAllByRole("button", { name: "Open evidence E1" })).toHaveLength(2);
    expect(screen.getByText("E9 not found")).toBeVisible();
    expect(screen.getByText(/Checkout spins forever/)).toBeVisible();
    expect(screen.getByRole("link", { name: /Export Markdown/ })).toHaveAttribute(
      "href",
      `${WS}/documents/${DOC}/export`,
    );
  });

  it("shows the cited words next to each statement on hover, on request or all at once", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/documents/${DOC}`]: () => json(doc),
    });
    await renderSignedIn(`/prds/${DOC}`);
    const problem = await screen.findByRole("region", { name: "Problem" });
    const chip = within(problem).getByRole("button", { name: "Open evidence E1" });
    expect(chip).toHaveAttribute(
      "title",
      "E1: “Checkout spins forever after I tap Pay. Email me at [EMAIL]”",
    );
    expect(screen.queryByRole("group", { name: "Cited quotes" })).toBeNull();

    // One statement: its known citations only ([E9] names no record, so it has none to show).
    const toggle = within(problem).getByRole("button", { name: "Quotes (1)" });
    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    const quotes = within(problem).getByRole("group", { name: "Cited quotes" });
    expect(within(quotes).getByText(/Checkout spins forever after I tap Pay/)).toBeVisible();
    expect(within(quotes).getByText("E1")).toBeVisible();

    // Every statement at once, for checking the whole draft.
    const all = screen.getByRole("button", { name: /Show every quote/ });
    await userEvent.click(all);
    expect(screen.getByRole("button", { name: /Hide quotes/ })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getAllByRole("group", { name: "Cited quotes" })).toHaveLength(2);
    expect(screen.queryByRole("button", { name: /Quotes \(/ })).toBeNull();
  });

  it("saves edits as a new version against the version it started from", async () => {
    let saved: unknown;
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/documents/${DOC}`]: (_path, init) => {
        if (init?.method === "PATCH") {
          saved = jsonBody(init);
          return json({
            ...doc,
            current_version: 2,
            title: "Checkout PRD",
            issues_list: [],
            issues: 0,
          });
        }
        return json(doc);
      },
      [`${WS}/documents`]: () => json({ items: [], next_cursor: null }),
    });
    await renderSignedIn(`/prds/${DOC}`);
    await userEvent.click(await screen.findByRole("button", { name: /Edit/ }));
    const title = screen.getByLabelText("Title");
    await userEvent.clear(title);
    await userEvent.type(title, "Checkout PRD");
    await userEvent.click(screen.getByRole("button", { name: "Save as a new version" }));
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1, name: "Checkout PRD" })).toBeVisible();
    });
    expect(saved).toMatchObject({ base_version: 1, title: "Checkout PRD" });
    expect((saved as { sections: unknown[] }).sections).toHaveLength(7);
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "PATCH")).toBe(true);
  });

  it("says plainly while the draft is being written and when it was not written", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/documents/${DOC}`]: () => json({ ...doc, status: "generation_failed", sections: [] }),
    });
    await renderSignedIn(`/prds/${DOC}`);
    expect(await screen.findByText("This PRD was not written")).toBeVisible();
  });
});
