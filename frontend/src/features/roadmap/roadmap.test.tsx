import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { applyMove } from "@/features/roadmap/queries";
import type { MilestoneOut, RoadmapItemOut, RoadmapOut } from "@/lib/api/types";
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
const RM = "7a000000-0000-4000-8000-000000000001";

function item(n: number, over: Partial<RoadmapItemOut> = {}): RoadmapItemOut {
  return {
    item_id: `i${String(n)}`,
    opportunity_id: `o${String(n)}`,
    kind: "theme",
    source_id: `t${String(n)}`,
    title: `Item ${String(n)}`,
    position: 0,
    in_current_run: true,
    score: 20 - n,
    rank: n,
    record_count: 10 * n,
    effort_weeks: 2,
    effort_origin: "default",
    carried_over: false,
    manual_position: false,
    prd: null,
    ...over,
  };
}

const roadmap: RoadmapOut = {
  id: RM,
  name: "Roadmap",
  status: "draft",
  capacity_per_lane_weeks: 4,
  created_at: "2026-12-04T10:00:00Z",
  lanes: {
    now: [item(1, { prd: { id: "d1", status: "draft" } }), item(2, { position: 1 })],
    next: [
      item(3, { kind: "request", effort_weeks: 5, effort_origin: "person", carried_over: true }),
    ],
    later: [item(4, { in_current_run: false, score: null, rank: null, record_count: null })],
    unscheduled: [],
  },
  lane_weeks: { now: 4, next: 5, later: 2, unscheduled: 0 },
};

describe("Roadmap (IMP-52)", () => {
  it("moves an item the way the server does: out of its lane, into the new slot", () => {
    const moved = applyMove(roadmap, { itemId: "i1", lane: "next", position: 1 });
    expect(moved.lanes.now.map((i) => [i.item_id, i.position])).toEqual([["i2", 0]]);
    expect(moved.lanes.next.map((i) => i.item_id)).toEqual(["i3", "i1"]);
    expect(moved.lanes.next[1]?.manual_position).toBe(true);
    expect(moved.lane_weeks).toMatchObject({ now: 2, next: 7 });
    const end = applyMove(roadmap, { itemId: "i3", lane: "now", position: 99 });
    expect(end.lanes.now.map((i) => i.item_id)).toEqual(["i1", "i2", "i3"]);
  });

  it("offers to propose a roadmap when there is none", async () => {
    let proposed: unknown;
    let created = false;
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/roadmaps`]: (_path, init) => {
        if (init?.method === "POST") {
          proposed = jsonBody(init);
          created = true;
          return json(roadmap, 201);
        }
        const items = created ? [{ id: RM, name: "Roadmap", created_at: "x", item_count: 4 }] : [];
        return json({ items, next_cursor: null });
      },
      [`${WS}/roadmaps/${RM}`]: () => json(roadmap),
    });
    await renderSignedIn("/roadmap");
    expect(await screen.findByText("No roadmap yet")).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Propose roadmap" }));
    expect(await screen.findByRole("heading", { level: 2, name: "Now" })).toBeVisible();
    expect(proposed).toEqual({ capacity_per_lane_weeks: 6 });
  });

  it("shows lanes with capacity, scores, effort origin, evidence and PRD links", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/roadmaps`]: () =>
        json({ items: [{ id: RM, name: "Roadmap", created_at: "x", item_count: 4 }] }),
      [`${WS}/roadmaps/${RM}`]: () => json(roadmap),
    });
    await renderSignedIn("/roadmap");
    const now = await screen.findByRole("region", { name: "Now" });
    expect(within(now).getByText("4 weeks of 4 weeks")).toBeVisible();
    const next = screen.getByRole("region", { name: "Next" });
    expect(within(next).getByText(/over capacity/)).toBeVisible();
    expect(within(next).getByText("(estimated)")).toBeVisible();

    const first = within(now).getByRole("listitem", { name: "Item 1" });
    expect(within(first).getByRole("link", { name: /PRD \(draft\)/ })).toHaveAttribute(
      "href",
      "/prds/d1",
    );
    expect(within(first).getByRole("link", { name: "Score and evidence" })).toHaveAttribute(
      "href",
      "/priorities?item=t1",
    );
    const second = within(now).getByRole("listitem", { name: "Item 2" });
    expect(within(second).getByRole("button", { name: "Generate PRD" })).toBeVisible();
    const old = screen.getByRole("listitem", { name: "Item 4" });
    expect(within(old).getByText(/No longer present in the latest analysis/)).toBeVisible();
    const carried = within(next).getByRole("listitem", { name: "Item 3" });
    expect(within(carried).getByText("Carried over from previous run")).toBeVisible();
    expect(within(first).queryByText(/Carried over/)).toBeNull();
    expect(screen.queryByRole("region", { name: "Unscheduled" })).toBeNull();
  });

  it("saves keyboard moves and lane changes", async () => {
    const moves: unknown[] = [];
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/roadmaps`]: () =>
        json({ items: [{ id: RM, name: "Roadmap", created_at: "x", item_count: 4 }] }),
      [`${WS}/roadmaps/${RM}`]: () => json(roadmap),
      [`${WS}/roadmaps/${RM}/items/i1`]: (_path, init) => {
        moves.push(jsonBody(init));
        return json(roadmap);
      },
    });
    await renderSignedIn("/roadmap");
    await userEvent.click(await screen.findByRole("button", { name: "Move Item 1 down" }));
    await waitFor(() => {
      expect(moves).toEqual([{ lane: "now", position: 1 }]);
    });
    await waitFor(() => {
      expect(screen.getByRole("combobox", { name: "Lane for Item 1" })).toBeEnabled();
    });
    await userEvent.selectOptions(
      screen.getByRole("combobox", { name: "Lane for Item 1" }),
      "later",
    );
    await waitFor(() => {
      expect(moves).toEqual([
        { lane: "now", position: 1 },
        { lane: "later", position: 999 },
      ]);
    });
  });

  it("lets Viewers read the roadmap without move controls", async () => {
    mockFetch({
      "/api/v1/auth/me": () =>
        json({
          ...signedInMe,
          memberships: [{ ...signedInMe.memberships[0], role: "viewer" }],
        }),
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/roadmaps`]: () =>
        json({ items: [{ id: RM, name: "Roadmap", created_at: "x", item_count: 4 }] }),
      [`${WS}/roadmaps/${RM}`]: () => json(roadmap),
    });
    await renderSignedIn("/roadmap");
    expect(await screen.findByRole("region", { name: "Now" })).toBeVisible();
    expect(screen.queryByRole("button", { name: /Move Item/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Propose/ })).toBeNull();
  });

  describe("Milestones (IMP-75)", () => {
    const milestone: MilestoneOut = {
      id: "m1",
      status: "suggested",
      lane: "now",
      position: 0,
      title: "Reliable checkout",
      goal: "- Customers finish paying without errors. [E1]",
      rationale: "- Both items come from the same failed payments. [E2]",
      written: true,
      edited: false,
      reasons: [
        { kind: "shared_records", text: "“Item 1” and “Item 2” share 12 customer records." },
      ],
      facts: ["Lane: Now"],
      items: [
        {
          item_id: "i1",
          title: "Item 1",
          kind: "theme",
          source_id: "t1",
          lane: "now",
          rank: 1,
          score: 19,
          effort_weeks: 2,
        },
        {
          item_id: "i2",
          title: "Item 2",
          kind: "theme",
          source_id: "t2",
          lane: "next",
          rank: 2,
          score: 18,
          effort_weeks: 2,
        },
      ],
      effort_weeks: 4,
      evidence: [
        {
          code: "E1",
          record_id: "r1",
          text: "Payment spins forever.",
          source_type: "review",
          occurred_at: null,
        },
        {
          code: "E2",
          record_id: "r2",
          text: "Card declined twice.",
          source_type: "ticket",
          occurred_at: null,
        },
      ],
      issues: [],
      model: "qwen3:4b",
      prompt_version: "1.0.0",
      created_at: "2026-12-15T10:00:00Z",
      decided_at: null,
    };
    const base = {
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/roadmaps`]: () =>
        json({ items: [{ id: RM, name: "Roadmap", created_at: "x", item_count: 4 }] }),
      [`${WS}/roadmaps/${RM}`]: () => json(roadmap),
    };

    function milestonesRoute(body: object) {
      return { [`${WS}/roadmaps/${RM}/milestones`]: () => json(body) };
    }

    it("starts a suggestion run and says it is running", async () => {
      let started = false;
      mockFetch({
        ...base,
        [`${WS}/roadmaps/${RM}/milestones`]: (_path, init) => {
          if (init?.method === "POST") {
            started = true;
            return json({ job_id: "j1", resource_id: RM, status: "queued" }, 202);
          }
          return json({ roadmap_id: RM, generating: started, last_run: null, milestones: [] });
        },
      });
      await renderSignedIn("/roadmap");
      expect(await screen.findByText(/No milestones yet/)).toBeVisible();
      await userEvent.click(screen.getByRole("button", { name: "Suggest milestones" }));
      expect(await screen.findByText(/Suggesting milestones\./)).toBeVisible();
      expect(screen.getByRole("button", { name: "Suggesting…" })).toBeDisabled();
      expect(started).toBe(true);
    });

    it("shows cited goals, computed reasons and moved items, and accepts a milestone", async () => {
      const patches: unknown[] = [];
      mockFetch({
        ...base,
        ...milestonesRoute({
          roadmap_id: RM,
          generating: false,
          last_run: "succeeded",
          milestones: [milestone],
        }),
        [`${WS}/roadmaps/${RM}/milestones/m1`]: (_path, init) => {
          patches.push(jsonBody(init));
          return json({ ...milestone, status: "accepted" });
        },
      });
      await renderSignedIn("/roadmap");
      const card = await screen.findByRole("listitem", { name: "Reliable checkout" });
      expect(within(card).getByText("Now · 2 items · 4 weeks")).toBeVisible();
      expect(within(card).getByRole("button", { name: "Open evidence E1" })).toBeVisible();
      expect(within(card).getByText(/share 12 customer records/)).toBeVisible();
      expect(within(card).getByText(/moved to Next/)).toBeVisible();
      expect(within(card).getByRole("link", { name: "Item 1" })).toHaveAttribute(
        "href",
        "/priorities?item=t1",
      );
      await userEvent.click(within(card).getByRole("button", { name: "Accept" }));
      await waitFor(() => {
        expect(patches).toEqual([{ status: "accepted" }]);
      });
    });

    it("says when a goal failed the checks, and gives Viewers no controls", async () => {
      mockFetch({
        ...base,
        "/api/v1/auth/me": () =>
          json({ ...signedInMe, memberships: [{ ...signedInMe.memberships[0], role: "viewer" }] }),
        ...milestonesRoute({
          roadmap_id: RM,
          generating: false,
          last_run: "succeeded_with_errors",
          milestones: [
            {
              ...milestone,
              written: false,
              goal: "",
              rationale: "",
              title: "Now: Item 1 and 1 more",
            },
          ],
        }),
      });
      await renderSignedIn("/roadmap");
      const card = await screen.findByRole("listitem", { name: "Now: Item 1 and 1 more" });
      expect(within(card).getByText(/did not pass the evidence checks/)).toBeVisible();
      expect(screen.getByText(/Some goals did not pass the evidence checks/)).toBeVisible();
      expect(screen.queryByRole("button", { name: "Accept" })).toBeNull();
      expect(screen.queryByRole("button", { name: /Suggest/ })).toBeNull();
    });
  });
});
