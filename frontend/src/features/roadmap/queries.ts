import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { ApprovalInput } from "@/features/approvals/ApprovalPanel";
import { api } from "@/lib/api/endpoints";
import type { MilestoneIn, ProposeRoadmapIn, RoadmapLane, RoadmapOut } from "@/lib/api/types";

export const LANES: RoadmapLane[] = ["now", "next", "later", "unscheduled"];

export const roadmapKeys = {
  list: (ws: string) => ["roadmaps", ws] as const,
  detail: (ws: string, id: string) => ["roadmaps", ws, id] as const,
};

export function useRoadmaps(ws: string | undefined) {
  return useQuery({
    queryKey: roadmapKeys.list(ws ?? "none"),
    queryFn: ({ signal }) => api.roadmaps(ws ?? "", signal),
    enabled: Boolean(ws),
  });
}

export function useRoadmap(ws: string, id: string | undefined) {
  return useQuery({
    queryKey: roadmapKeys.detail(ws, id ?? "none"),
    queryFn: ({ signal }) => api.roadmap(ws, id ?? "", signal),
    enabled: Boolean(id),
  });
}

export function useProposeRoadmap(ws: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: ProposeRoadmapIn) => api.proposeRoadmap(ws, body),
    onSuccess: (roadmap) => {
      client.setQueryData(roadmapKeys.detail(ws, roadmap.id), roadmap);
      void client.invalidateQueries({ queryKey: roadmapKeys.list(ws), exact: true });
    },
  });
}

export interface Move {
  itemId: string;
  lane: RoadmapLane;
  position: number;
}

/** The board after one move, as the server will compute it: shown at once while it saves. */
export function applyMove(roadmap: RoadmapOut, move: Move): RoadmapOut {
  const lanes = Object.fromEntries(
    LANES.map((lane) => [lane, roadmap.lanes[lane].filter((i) => i.item_id !== move.itemId)]),
  ) as RoadmapOut["lanes"];
  const item = LANES.flatMap((lane) => roadmap.lanes[lane]).find((i) => i.item_id === move.itemId);
  if (!item) return roadmap;
  const target = lanes[move.lane];
  target.splice(Math.min(move.position, target.length), 0, { ...item, manual_position: true });
  for (const lane of LANES) lanes[lane] = lanes[lane].map((i, position) => ({ ...i, position }));
  const laneWeeks = Object.fromEntries(
    LANES.map((lane) => [lane, lanes[lane].reduce((sum, i) => sum + i.effort_weeks, 0)]),
  ) as RoadmapOut["lane_weeks"];
  return { ...roadmap, lanes, lane_weeks: laneWeeks };
}

export function useMoveItem(ws: string, id: string) {
  const client = useQueryClient();
  const key = roadmapKeys.detail(ws, id);
  return useMutation({
    mutationFn: (move: Move) =>
      api.moveRoadmapItem(ws, id, move.itemId, { lane: move.lane, position: move.position }),
    onMutate: async (move) => {
      await client.cancelQueries({ queryKey: key });
      const before = client.getQueryData<RoadmapOut>(key);
      if (before) client.setQueryData(key, applyMove(before, move));
      return { before };
    },
    onError: (_error, _move, context) => {
      if (context?.before) client.setQueryData(key, context.before);
    },
    onSuccess: (roadmap) => {
      client.setQueryData(key, roadmap);
    },
  });
}

/** Approve or send back the roadmap on screen; a refusal reloads it, as someone changed it. */
export function useDecideRoadmap(ws: string, { id, version }: RoadmapOut) {
  const client = useQueryClient();
  const key = roadmapKeys.detail(ws, id);
  return useMutation({
    mutationFn: ({ reason }: ApprovalInput) =>
      reason === undefined
        ? api.approveRoadmap(ws, id, { version })
        : api.sendBackRoadmap(ws, id, { version, reason }),
    onSuccess: (roadmap) => {
      client.setQueryData(key, roadmap);
    },
    onError: () => client.invalidateQueries({ queryKey: key }),
  });
}

const ACTIVE_MILESTONES = 2_000;

export function useMilestones(ws: string, id: string) {
  return useQuery({
    queryKey: ["milestones", ws, id] as const,
    queryFn: ({ signal }) => api.milestones(ws, id, signal),
    refetchInterval: (q) => (q.state.data?.generating ? ACTIVE_MILESTONES : false),
  });
}

export function useSuggestMilestones(ws: string, id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => api.suggestMilestones(ws, id),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["milestones", ws, id] }),
  });
}

export function useUpdateMilestone(ws: string, id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ milestoneId, body }: { milestoneId: string; body: MilestoneIn }) =>
      api.updateMilestone(ws, id, milestoneId, body),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["milestones", ws, id] });
      // An accepted milestone is part of the plan: changing it returns the roadmap to draft.
      void client.invalidateQueries({ queryKey: roadmapKeys.detail(ws, id) });
    },
  });
}
