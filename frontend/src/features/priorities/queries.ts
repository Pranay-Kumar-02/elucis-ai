import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api/endpoints";
import type { PrioritiesOut, PriorityKind, ScoringIn } from "@/lib/api/types";

export const prioritiesKeys = {
  /** Without an import this key is also the prefix of every scoped ranking (IMP-83). */
  list: (ws: string, importId?: string) =>
    importId ? (["priorities", ws, importId] as const) : (["priorities", ws] as const),
};

export function usePriorities(ws: string | undefined, importId?: string) {
  return useQuery({
    queryKey: prioritiesKeys.list(ws ?? "none", importId),
    queryFn: ({ signal }) => api.priorities(ws ?? "", importId, signal),
    enabled: Boolean(ws),
  });
}

/** Rank change per item ID between two rankings (positive = moved up), FR-PRI-05. */
export function movement(before: PrioritiesOut | undefined, after: PrioritiesOut | undefined) {
  const old = new Map(before?.items.map((i) => [i.id, i.rank]));
  const moves: Record<string, number> = {};
  for (const item of after?.items ?? []) {
    const was = old.get(item.id);
    if (was !== undefined && was !== item.rank) moves[item.id] = was - item.rank;
  }
  return moves;
}

/** Set or clear a person's Effort; resolves with the items that moved in the new ranking. */
export function useSetEffort(ws: string, importId?: string) {
  const client = useQueryClient();
  const key = prioritiesKeys.list(ws, importId);
  return useMutation({
    mutationFn: async (input: { kind: PriorityKind; id: string; weeks: number | null }) => {
      const before = client.getQueryData<PrioritiesOut>(key);
      await api.setEffort(ws, input.kind, input.id, input.weeks);
      void client.invalidateQueries({ queryKey: ["roadmaps", ws] }); // efforts are part of them
      // The prefix refreshes the full ranking and every per-import one (IMP-83).
      await client.invalidateQueries({ queryKey: prioritiesKeys.list(ws) });
      return movement(before, client.getQueryData<PrioritiesOut>(key));
    },
  });
}

/** Choose the workspace's framework (Owner); resolves with the items that moved (IMP-72). */
export function useSetScoring(ws: string, importId?: string) {
  const client = useQueryClient();
  const key = prioritiesKeys.list(ws, importId);
  return useMutation({
    mutationFn: async (input: ScoringIn) => {
      const before = client.getQueryData<PrioritiesOut>(key);
      await api.setScoring(ws, input);
      // The prefix refreshes the full ranking and every per-import one (IMP-83).
      await client.invalidateQueries({ queryKey: prioritiesKeys.list(ws) });
      return movement(before, client.getQueryData<PrioritiesOut>(key));
    },
  });
}
