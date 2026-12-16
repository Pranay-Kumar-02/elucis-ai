import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api/endpoints";

/** How often a report being written is checked again. */
const WRITING_POLL_MS = 3000;

export const reportKeys = {
  list: (ws: string) => ["reports", ws] as const,
  detail: (ws: string, id: string) => ["reports", ws, id] as const,
};

export function useReports(ws: string | undefined) {
  return useQuery({
    queryKey: reportKeys.list(ws ?? "none"),
    queryFn: ({ signal }) => api.reports(ws ?? "", signal),
    enabled: Boolean(ws),
    refetchInterval: (q) =>
      q.state.data?.items.some((r) => r.status === "generating") ? WRITING_POLL_MS : false,
  });
}

export function useReport(ws: string, id: string) {
  return useQuery({
    queryKey: reportKeys.detail(ws, id),
    queryFn: ({ signal }) => api.report(ws, id, signal),
    enabled: Boolean(ws),
    refetchInterval: (q) => (q.state.data?.status === "generating" ? WRITING_POLL_MS : false),
  });
}

export function useStartReport(ws: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => api.startReport(ws),
    onSettled: () => client.invalidateQueries({ queryKey: reportKeys.list(ws) }),
  });
}
