import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { prioritiesKeys } from "@/features/priorities/queries";
import { api } from "@/lib/api/endpoints";
import type { MetricLinkIn, ReleaseIn } from "@/lib/api/types";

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

export const conflictsKey = (ws: string) => ["metrics", ws, "conflicts"] as const;

export function useConflicts(ws: string | undefined) {
  return useQuery({
    queryKey: conflictsKey(ws ?? "none"),
    queryFn: ({ signal }) => api.conflicts(ws ?? "", signal),
    enabled: Boolean(ws),
  });
}

/** Link or unlink a metric; priorities (scores, Confidence) and conflicts are read again. */
export function useMetricLinkChange(ws: string) {
  const client = useQueryClient();
  const refresh = async () => {
    await Promise.all([
      client.invalidateQueries({ queryKey: prioritiesKeys.list(ws) }),
      client.invalidateQueries({ queryKey: conflictsKey(ws) }),
    ]);
  };
  const create = useMutation({
    mutationFn: (body: MetricLinkIn) => api.createMetricLink(ws, body),
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.removeMetricLink(ws, id),
    onSuccess: refresh,
  });
  return { create, remove };
}
