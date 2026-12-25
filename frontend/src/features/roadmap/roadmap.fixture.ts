import type { RoadmapItemOut, RoadmapOut } from "@/lib/api/types";

export const RM = "7a000000-0000-4000-8000-000000000001";

export function item(n: number, over: Partial<RoadmapItemOut> = {}): RoadmapItemOut {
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

export const roadmap: RoadmapOut = {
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
  version: "v1",
  last_decision: null,
  decisions: [],
};
