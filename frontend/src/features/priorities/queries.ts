import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api/endpoints";
import type { PrioritiesOut, PriorityKind, ScoringIn } from "@/lib/api/types";

export const prioritiesKeys = {
  list: (ws: string) => ["priorities", ws] as const,
};

export function usePriorities(ws: string | undefined) {
  return useQuery({
    queryKey: prioritiesKeys.list(ws ?? "none"),
    queryFn: ({ signal }) => api.priorities(ws ?? "", signal),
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
export function useSetEffort(ws: string) {
  const client = useQueryClient();
  const key = prioritiesKeys.list(ws);
  return useMutation({
    mutationFn: async (input: { kind: PriorityKind; id: string; weeks: number | null }) => {
      const before = client.getQueryData<PrioritiesOut>(key);
      await api.setEffort(ws, input.kind, input.id, input.weeks);
      await client.invalidateQueries({ queryKey: key });
      return movement(before, client.getQueryData<PrioritiesOut>(key));
    },
  });
}

/** Choose the workspace's framework (Owner); resolves with the items that moved (IMP-72). */
export function useSetScoring(ws: string) {
  const client = useQueryClient();
  const key = prioritiesKeys.list(ws);
  return useMutation({
    mutationFn: async (input: ScoringIn) => {
      const before = client.getQueryData<PrioritiesOut>(key);
      await api.setScoring(ws, input);
      await client.invalidateQueries({ queryKey: key });
      return movement(before, client.getQueryData<PrioritiesOut>(key));
    },
  });
}
