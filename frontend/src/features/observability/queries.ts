import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api/endpoints";
import type { ObservabilityWindow } from "@/lib/api/types";

export const observabilityKeys = {
  all: (ws: string) => ["observability", ws] as const,
  overview: (ws: string, window: ObservabilityWindow) =>
    ["observability", ws, "overview", window] as const,
  logs: (ws: string, level: string, requestId: string) =>
    ["observability", ws, "logs", level, requestId] as const,
  lineage: (ws: string, recordId: string) => ["observability", ws, "lineage", recordId] as const,
};

/** Health, queue, runs, errors and model latency; refreshed every 15 seconds. */
export function useObservability(ws: string, window: ObservabilityWindow) {
  return useQuery({
    queryKey: observabilityKeys.overview(ws, window),
    queryFn: ({ signal }) => api.observability(ws, window, signal),
    refetchInterval: 15_000,
    // Another period keeps the figures on screen until its own arrive (the Refresh button
    // spins meanwhile). Only within one workspace: another workspace's figures never show.
    placeholderData: (previous, query) => (query?.queryKey[1] === ws ? previous : undefined),
  });
}

export function useLogs(ws: string, level: "info" | "warning", requestId: string) {
  return useQuery({
    queryKey: observabilityKeys.logs(ws, level, requestId),
    queryFn: ({ signal }) => api.observabilityLogs(ws, { level, requestId }, signal),
    refetchInterval: 15_000,
  });
}

export function useLineage(ws: string, recordId: string | null) {
  return useQuery({
    queryKey: observabilityKeys.lineage(ws, recordId ?? "none"),
    queryFn: ({ signal }) => api.lineage(ws, recordId ?? "", signal),
    enabled: Boolean(recordId),
    retry: false,
  });
}
