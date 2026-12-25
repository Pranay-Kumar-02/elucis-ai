import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { DecisionOut, ReportDetailOut } from "@/lib/api/types";
import {
  apiError,
  healthyResponse,
  json,
  jsonBody,
  mockFetch,
  renderSignedIn,
  signedInMe,
  workspaceId,
} from "@/test/utils";

const WS = `/api/v1/workspaces/${workspaceId}`;
const ID = "4e900000-0000-4000-8000-000000000001";

const report: ReportDetailOut = {
  id: ID,
  title: "Executive summary, 15 Dec 2026",
  status: "draft",
  current_version: 1,
  issues: 0,
  last_decision: null,
  created_at: "2026-12-15T10:00:00Z",
  snapshot: {
    generated_at: "2026-12-15T10:00:00+00:00",
    run_finished_at: "2026-12-14T09:00:00+00:00",
    framework: "RICE",
    item_count: 40,
    pain_points: [{ rank: 1, title: "Checkout freezes", records: 1200, trend: "up" }],
    requests: [{ rank: 2, title: "Dark mode", records: 30 }],
    priorities: [
      { rank: 1, kind: "theme", title: "Checkout freezes", score: 30.5, effort: 2, records: 1200 },
      { rank: 2, kind: "request", title: "Dark mode", score: 12, effort: 1, records: 30 },
    ],
    usage: { behaviour_data: false, message: null, linked: [], conflicts: [] },
    roadmap: {
      name: "Roadmap",
      capacity: 6,
      lanes: { now: ["Checkout freezes"], next: ["Dark mode"], later: [] },
      lane_weeks: { now: 2, next: 1, later: 0 },
      milestones: [
        { title: "Reliable payments", lane: "now", items: ["Checkout freezes"], effort: 2 },
      ],
    },
  },
  sections: [
    { key: "summary", title: "Summary", markdown: "- Customers cannot pay. [E1]" },
    { key: "pain_points", title: "Top pain points and trends", markdown: "- Freezes lead. [E1]" },
    { key: "feedback_usage", title: "Feedback and usage", markdown: "" },
    { key: "priorities", title: "Top priorities", markdown: "- Fix checkout first. [E1]" },
    { key: "roadmap", title: "Roadmap and milestones", markdown: "" },
    { key: "risks", title: "Risks", markdown: "- Evidence is thin. [E1]" },
    { key: "open_questions", title: "Open questions", markdown: "- Which cards fail?" },
  ],
  facts: ["Priority items ranked: 40 by RICE"],
  evidence: [
    {
      code: "E1",
      record_id: "7f3c0000-0000-4000-8000-000000000000",
      text: "Checkout spins forever after I tap Pay.",
      source_type: "review",
      occurred_at: "2026-10-02T00:00:00Z",
    },
  ],
  issues_list: [],
  decisions: [],
  model: "qwen3:4b",
  prompt_version: "1.0.0",
};

const approval: DecisionOut = {
  id: "a1",
  decision: "approved",
  version: 1,
  content_hash: "ab",
  by: "Ravi",
  at: "2026-12-16T09:00:00Z",
  reason: null,
  acknowledged: 1,
};

describe("Report approval (IMP-94)", () => {
  it("approves a report once its flagged claim is ticked", async () => {
    let sent: unknown;
    const flagged = {
      ...report,
      issues_list: [
        { id: "f1", section: "risks", kind: "uncited_statement", detail: "No evidence cited" },
      ],
    };
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/reports/${ID}`]: () => json(flagged),
      [`${WS}/reports/${ID}/approve`]: (_p, init) => {
        sent = jsonBody(init);
        return json({
          ...flagged,
          status: "approved",
          last_decision: approval,
          decisions: [approval],
        });
      },
    });
    await renderSignedIn(`/reports/${ID}`);
    const panel = await screen.findByRole("region", { name: "Approval" });
    await userEvent.click(within(panel).getByRole("button", { name: "Approve…" }));
    const approve = within(panel).getByRole("button", { name: "Approve" });
    expect(approve).toBeDisabled();
    await userEvent.click(within(panel).getByRole("checkbox", { name: /Risks: No evidence/ }));
    await userEvent.click(approve);
    expect(await within(panel).findByText(/Approved by Ravi/)).toBeVisible();
    expect(sent).toEqual({ version: 1, acknowledged_claim_ids: ["f1"] });
  });

  it("shows Viewers a sent-back report and its reason without any action", async () => {
    const sentBack = { ...approval, decision: "sent_back" as const, reason: "Name the risks" };
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      "/api/v1/auth/me": () =>
        json({ ...signedInMe, memberships: [{ ...signedInMe.memberships[0], role: "viewer" }] }),
      [`${WS}/reports/${ID}`]: () =>
        json({ ...report, last_decision: sentBack, decisions: [sentBack] }),
    });
    await renderSignedIn(`/reports/${ID}`);
    const panel = await screen.findByRole("region", { name: "Approval" });
    expect(within(panel).getByText("Sent back")).toBeVisible();
    expect(within(panel).getByText("Name the risks")).toBeVisible();
    expect(within(panel).queryByRole("button")).toBeNull();
  });
});

describe("Reports (IMP-76)", () => {
  it("lists reports and generates one, then opens it", async () => {
    const user = userEvent.setup();
    const fetch = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/reports`]: (_p, init) =>
        init?.method === "POST"
          ? json({ job_id: "j1", resource_id: ID }, 202)
          : json({ items: [{ ...report, issues: 2 }], next_cursor: null }),
      [`${WS}/reports/${ID}`]: () => json({ ...report, status: "generating" }),
    });
    await renderSignedIn("/reports");
    const row = await screen.findByRole("link", { name: /Executive summary, 15 Dec 2026/ });
    expect(row).toHaveAttribute("href", `/reports/${ID}`);
    expect(within(row).getByText("2 citation flags")).toBeVisible();

    await user.click(screen.getByRole("button", { name: /Generate executive summary/ }));
    expect(
      await screen.findByRole("heading", { name: "Writing the executive summary" }),
    ).toBeVisible();
    expect(fetch.mock.calls.some(([, init]) => init?.method === "POST")).toBe(true);
  });

  it("says why a report cannot start and hides the button from viewers", async () => {
    const user = userEvent.setup();
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/reports`]: (_p, init) =>
        init?.method === "POST"
          ? apiError(
              422,
              "no_priorities",
              "There is nothing to summarise yet. Run an analysis first.",
            )
          : json({ items: [], next_cursor: null }),
    });
    await renderSignedIn("/reports");
    expect(await screen.findByText("No reports yet")).toBeVisible();
    await user.click(screen.getByRole("button", { name: /Generate executive summary/ }));
    expect(await screen.findByText(/nothing to summarise yet/)).toBeVisible();
  });

  it("gives viewers the reports without the generate button", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      "/api/v1/auth/me": () =>
        json({ ...signedInMe, memberships: [{ ...signedInMe.memberships[0], role: "viewer" }] }),
      [`${WS}/reports`]: () => json({ items: [], next_cursor: null }),
    });
    await renderSignedIn("/reports");
    expect(await screen.findByText(/An Owner or Editor can generate/)).toBeVisible();
    expect(screen.queryByRole("button", { name: /Generate executive summary/ })).toBeNull();
  });

  it("shows database figures beside the cited narrative and exports Markdown and PDF", async () => {
    const user = userEvent.setup();
    const print = vi.fn();
    vi.stubGlobal("print", print);
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/reports/${ID}`]: () => json(report),
    });
    await renderSignedIn(`/reports/${ID}`);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Executive summary, 15 Dec 2026" }),
    ).toBeVisible();
    expect(screen.getByText(/Every statement except the open questions cites/)).toBeVisible();

    const pains = screen.getByRole("group", { name: "Pain point figures" });
    expect(
      within(pains).getByRole("row", { name: /1 Checkout freezes 1,200 Rising/ }),
    ).toBeVisible();
    const priorities = screen.getByRole("group", { name: "Priority figures" });
    expect(within(priorities).getByRole("columnheader", { name: "RICE score" })).toBeVisible();
    expect(within(priorities).getByText("30.5")).toBeVisible();
    const usage = screen.getByRole("region", { name: "Feedback and usage" });
    expect(within(usage).getByText(/No usage data has been imported/)).toBeVisible();
    const road = screen.getByRole("region", { name: "Roadmap and milestones" });
    expect(within(road).getByText(/Milestone “Reliable payments”/)).toBeVisible();

    expect(screen.getAllByRole("button", { name: "Open evidence E1" })).toHaveLength(4);
    expect(screen.getByText("Checkout spins forever after I tap Pay.")).toBeVisible();
    expect(screen.getByRole("link", { name: /Export Markdown/ })).toHaveAttribute(
      "href",
      `${WS}/reports/${ID}/export`,
    );
    await user.click(screen.getByRole("button", { name: /Download PDF/ }));
    expect(print).toHaveBeenCalledOnce();
    vi.unstubAllGlobals();
  });

  it("lists citation flags and explains a report that was not written", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/reports/${ID}`]: () =>
        json({
          ...report,
          issues_list: [
            { section: "risks", kind: "unknown_citation", detail: "[E9] names no evidence record" },
          ],
        }),
      [`${WS}/reports/r2`]: () => json({ ...report, id: "r2", status: "generation_failed" }),
    });
    const view = await renderSignedIn(`/reports/${ID}`);
    expect(await screen.findByText("Risks: [E9] names no evidence record")).toBeVisible();
    view.unmount();
    await renderSignedIn("/reports/r2");
    expect(await screen.findByText("This report was not written")).toBeVisible();
  });

  it("shows a deleted record's citation as deleted, without text or a link (IMP-89)", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/reports/${ID}`]: () =>
        json({
          ...report,
          evidence: [
            {
              code: "E1",
              record_id: null,
              text: "",
              source_type: "review",
              occurred_at: null,
              deleted: true,
            },
          ],
          issues_list: [
            {
              id: "f1",
              section: "risks",
              kind: "deleted_evidence",
              detail: "Cites a deleted record (E1): “Evidence is thin. [E1]”",
            },
          ],
        }),
    });
    await renderSignedIn(`/reports/${ID}`);
    expect(await screen.findByText(/Cites a deleted record \(E1\)/)).toBeVisible();
    expect(screen.getAllByText("E1 · Record deleted")).toHaveLength(4);
    expect(screen.queryByRole("button", { name: "Open evidence E1" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Open record/ })).toBeNull();
    expect(screen.getByText(/Its text is no longer kept anywhere/)).toBeVisible();
    expect(screen.queryByText("Checkout spins forever after I tap Pay.")).toBeNull();
  });
});
