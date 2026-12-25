import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { ApprovalInput } from "@/features/approvals/ApprovalPanel";
import { api } from "@/lib/api/endpoints";
import type { ReportDetailOut } from "@/lib/api/types";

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

/** Approve the report on screen, or send it back with a reason (IMP-94). */
export function useDecideReport(ws: string, report: ReportDetailOut) {
  const client = useQueryClient();
  const version = report.current_version;
  return useMutation({
    mutationFn: (input: ApprovalInput) =>
      input.reason === undefined
        ? api.approveReport(ws, report.id, { version, acknowledged_claim_ids: input.acknowledged })
        : api.sendBackReport(ws, report.id, { version, reason: input.reason }),
    onSuccess: (saved) => {
      client.setQueryData(reportKeys.detail(ws, report.id), saved);
      void client.invalidateQueries({ queryKey: reportKeys.list(ws), exact: true });
    },
    onError: () => client.invalidateQueries({ queryKey: reportKeys.detail(ws, report.id) }),
  });
}
