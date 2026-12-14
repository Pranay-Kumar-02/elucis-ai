import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api/endpoints";
import type { ReleaseIn } from "@/lib/api/types";

export const metricsKeys = {
  all: (ws: string) => ["metrics", ws] as const,
  list: (ws: string) => ["metrics", ws, "list"] as const,
  series: (ws: string, id: string) => ["metrics", ws, "series", id] as const,
  releases: (ws: string) => ["metrics", ws, "releases"] as const,
};

export function useMetrics(ws: string | undefined) {
  return useQuery({
    queryKey: metricsKeys.list(ws ?? "none"),
    queryFn: ({ signal }) => api.metrics(ws ?? "", signal),
    enabled: Boolean(ws),
  });
}

export function useMetricSeries(ws: string | undefined, id: string | undefined) {
  return useQuery({
    queryKey: metricsKeys.series(ws ?? "none", id ?? "none"),
    queryFn: ({ signal }) => api.metricSeries(ws ?? "", id ?? "", signal),
    enabled: Boolean(ws && id),
  });
}

export function useReleases(ws: string | undefined) {
  return useQuery({
    queryKey: metricsKeys.releases(ws ?? "none"),
    queryFn: ({ signal }) => api.releases(ws ?? "", signal),
    enabled: Boolean(ws),
  });
}

/** Register a release; series refetch so the new marker appears on the charts. */
export function useRegisterRelease(ws: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: ReleaseIn) => api.registerRelease(ws, body),
    onSuccess: () => client.invalidateQueries({ queryKey: metricsKeys.all(ws) }),
  });
}
