import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api/endpoints";
import type { InsightsFilters } from "@/lib/api/types";

export const insightsKeys = {
  summary: (ws: string, filters: InsightsFilters) => ["insights", ws, "summary", filters] as const,
  theme: (ws: string, id: string, filters: InsightsFilters) =>
    ["insights", ws, "theme", id, filters] as const,
  request: (ws: string, id: string, filters: InsightsFilters) =>
    ["insights", ws, "request", id, filters] as const,
  record: (ws: string, id: string) => ["insights", ws, "record", id] as const,
  themes: (ws: string) => ["insights", ws, "themes"] as const,
  requests: (ws: string, importId?: string) =>
    importId
      ? (["insights", ws, "requests", importId] as const)
      : (["insights", ws, "requests"] as const),
  imports: (ws: string) => ["insights", ws, "imports"] as const,
  changes: (ws: string, runId: string) => ["insights", ws, "changes", runId] as const,
  records: (ws: string, group: Record<string, string>) =>
    ["insights", ws, "records", group] as const,
};

/** Every theme of the current run (API-33), for the Themes page. */
export function useThemes(ws: string | undefined) {
  return useQuery({
    queryKey: insightsKeys.themes(ws ?? "none"),
    queryFn: ({ signal }) => api.themes(ws ?? "", signal),
    enabled: Boolean(ws),
  });
}

/** Every request group of the current run (API-37), for the Requests page. */
export function useRequests(ws: string | undefined, importId?: string) {
  return useQuery({
    queryKey: insightsKeys.requests(ws ?? "none", importId),
    queryFn: ({ signal }) => api.requests(ws ?? "", importId, signal),
    enabled: Boolean(ws),
  });
}

/** Finished feedback imports with their records in the current analysis (IMP-83). */
export function useImportScopes(ws: string | undefined) {
  return useQuery({
    queryKey: insightsKeys.imports(ws ?? "none"),
    queryFn: ({ signal }) => api.importScopes(ws ?? "", signal),
    enabled: Boolean(ws),
  });
}

/** A theme's or request group's records (API-26), 25 at a time, newest first. */
export function useGroupRecords(ws: string, group: { theme_id: string } | { request_id: string }) {
  return useInfiniteQuery({
    queryKey: insightsKeys.records(ws, group),
    queryFn: ({ pageParam, signal }) => api.groupRecords(ws, group, pageParam, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
}

/** Dashboard data; the previous result stays on screen while a new filter loads. */
export function useInsights(ws: string | undefined, filters: InsightsFilters, enabled = true) {
  return useQuery({
    queryKey: insightsKeys.summary(ws ?? "none", filters),
    queryFn: ({ signal }) => api.insights(ws ?? "", filters, signal),
    enabled: Boolean(ws) && enabled,
    placeholderData: keepPreviousData,
  });
}

export function useThemeDetail(ws: string, id: string, filters: InsightsFilters, open: boolean) {
  return useQuery({
    queryKey: insightsKeys.theme(ws, id, filters),
    queryFn: ({ signal }) => api.themeDetail(ws, id, filters, signal),
    enabled: open,
  });
}

export function useRequestDetail(ws: string, id: string, filters: InsightsFilters, open: boolean) {
  return useQuery({
    queryKey: insightsKeys.request(ws, id, filters),
    queryFn: ({ signal }) => api.requestDetail(ws, id, filters, signal),
    enabled: open,
  });
}

/** One feedback record for the evidence drawer (API-27). */
export function useRecordDetail(ws: string, id: string | null) {
  return useQuery({
    queryKey: insightsKeys.record(ws, id ?? "none"),
    queryFn: ({ signal }) => api.recordDetail(ws, id ?? "", signal),
    enabled: Boolean(id),
  });
}

/** What changed since the previous run, for the current run (IMP-87). */
export function useRunChanges(ws: string, runId: string) {
  return useQuery({
    queryKey: insightsKeys.changes(ws, runId),
    queryFn: ({ signal }) => api.runChanges(ws, signal),
  });
}
