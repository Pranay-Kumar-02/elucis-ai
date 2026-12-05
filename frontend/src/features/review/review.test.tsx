import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { ReviewDetailOut, ReviewItemOut, ReviewQueueOut } from "@/lib/api/types";
import {
  healthyResponse,
  json,
  jsonBody,
  mockFetch,
  renderSignedIn,
  signedInMe,
  workspaceId,
} from "@/test/utils";

const WS = `/api/v1/workspaces/${workspaceId}`;

function item(n: number, over: Partial<ReviewItemOut> = {}): ReviewItemOut {
  return {
    record_id: `r${String(n)}`,
    text: `Checkout freezes, report ${String(n)}`,
    source_type: "review",
    occurred_at: null,
    model: {
      category: "bug_report",
      sentiment: "negative",
      method: "llm",
      agreement: 0.2 * n,
      is_issue: true,
      is_request: false,
    },
    human: null,
    ...over,
  };
}

const queue: ReviewQueueOut = {
  run_id: "run-1",
  items: [item(1), item(2)],
  total: 3,
  reviewed: 1,
  next_offset: null,
};

function detail(source: ReviewItemOut): ReviewDetailOut {
  return {
    ...source,
    why: {
      method: "llm",
      model: "qwen3:4b",
      prompt_version: "1.1.0",
      run_id: "run-1",
      run_finished_at: "2026-12-05T10:00:00Z",
      theme_name: "Checkout freezes",
      request_title: null,
      classifier: {
        category: [
          { value: "usability_issue", probability: 0.41 },
          { value: "bug_report", probability: 0.2 },
        ],
        sentiment: [{ value: "negative", probability: 0.9 }],
      },
    },
    history: source.human ? [source.human] : [],
  };
}

function handlers(saved: unknown[] = []) {
  return {
    "/api/v1/health": () => json(healthyResponse),
    [`${WS}/review`]: () => json(queue),
    [`${WS}/review/r1`]: (_path: string, init?: RequestInit) => {
      if (init?.method === "PUT") {
        saved.push(jsonBody(init));
        return json(
          detail(
            item(1, {
              human: {
                version: 1,
                category: "bug_report",
                sentiment: "negative",
                is_issue: true,
                is_request: false,
                decision: "accepted",
                reviewed_by: "Priya",
                reviewed_at: "2026-12-05T11:00:00Z",
              },
            }),
          ),
        );
      }
      return json(detail(item(1)));
    },
    [`${WS}/review/r2`]: () => json(detail(item(2))),
  };
}

describe("Review (IMP-59)", () => {
  it("lists the least certain labels first and explains how each was labelled", async () => {
    mockFetch(handlers());
    await renderSignedIn("/review");
    expect(await screen.findByText("1 of 3 reviewed")).toBeVisible();
    expect(screen.getByRole("progressbar", { name: "Records reviewed" })).toHaveAttribute(
      "aria-valuenow",
      "1",
    );
    const list = screen.getByRole("region", { name: "Records to review" });
    expect(
      within(list)
        .getAllByRole("button")
        .map((b) => b.textContent),
    ).toEqual([expect.stringContaining("report 1"), expect.stringContaining("report 2")]);
    const panel = await screen.findByRole("region", { name: "Record under review" });
    expect(await within(panel).findByText(/qwen3:4b, prompt CP-02 1.1.0/)).toBeVisible();
    expect(within(panel).getByText("20%")).toBeVisible();
    expect(within(panel).getByText(/Usability issues 41%/)).toBeVisible();
    expect(within(panel).getByText(/it gives no reasons/)).toBeVisible();
  });

  it("accepts the model's labels with A, then moves to the next record", async () => {
    const saved: unknown[] = [];
    mockFetch(handlers(saved));
    await renderSignedIn("/review");
    const panel = await screen.findByRole("region", { name: "Record under review" });
    await within(panel).findByText(/qwen3:4b/);
    await userEvent.keyboard("a");
    await waitFor(() => {
      expect(saved).toHaveLength(1);
    });
    expect(saved[0]).toEqual({
      base_version: 0,
      category: "bug_report",
      sentiment: "negative",
      is_issue: true,
      is_request: false,
    });
    expect(
      await within(screen.getByRole("region", { name: "Record under review" })).findByText(
        "Checkout freezes, report 2",
      ),
    ).toBeVisible();
  });

  it("saves a correction from the form", async () => {
    const saved: unknown[] = [];
    mockFetch(handlers(saved));
    await renderSignedIn("/review");
    const panel = await screen.findByRole("region", { name: "Record under review" });
    await userEvent.selectOptions(await within(panel).findByLabelText("Category"), "question");
    await userEvent.click(within(panel).getByLabelText("Asks for a feature"));
    await userEvent.click(within(panel).getByRole("button", { name: /Save my labels/ }));
    await waitFor(() => {
      expect(saved).toHaveLength(1);
    });
    expect(saved[0]).toMatchObject({ category: "question", is_request: true, base_version: 0 });
  });

  it("asks the server for the chosen filters", async () => {
    const fetch = mockFetch(handlers());
    await renderSignedIn("/review");
    await screen.findByText("1 of 3 reviewed");
    await userEvent.selectOptions(screen.getByLabelText("Labelled by"), "classifier");
    await waitFor(() => {
      const urls = fetch.mock.calls.map(([input]) =>
        typeof input === "string" ? input : input instanceof URL ? input.href : input.url,
      );
      expect(urls.some((u) => u.includes("/review?") && u.includes("method=classifier"))).toBe(
        true,
      );
    });
  });

  it("lets Viewers read the queue but not save labels", async () => {
    const saved: unknown[] = [];
    mockFetch({
      ...handlers(saved),
      "/api/v1/auth/me": () =>
        json({ ...signedInMe, memberships: [{ ...signedInMe.memberships[0], role: "viewer" }] }),
    });
    await renderSignedIn("/review");
    expect(await screen.findByText("Owners and Editors can save labels.")).toBeVisible();
    expect(screen.queryByRole("button", { name: /Accept the model/ })).toBeNull();
    await userEvent.keyboard("a");
    expect(saved).toEqual([]);
  });

  it("says when there is no analysis to review", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/review`]: () =>
        json({ run_id: null, items: [], total: 0, reviewed: 0, next_offset: null }),
    });
    await renderSignedIn("/review");
    expect(await screen.findByText("No analysis yet")).toBeVisible();
  });
});
