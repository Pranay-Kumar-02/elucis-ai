import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { insightsKeys } from "@/features/insights/queries";
import { api } from "@/lib/api/endpoints";
import type { LabelIn, ReviewFilters } from "@/lib/api/types";

export const reviewKeys = {
  all: (ws: string) => ["review", ws] as const,
  queue: (ws: string, filters: ReviewFilters) => ["review", ws, "queue", filters] as const,
  item: (ws: string, id: string) => ["review", ws, "item", id] as const,
  agreement: (ws: string) => ["review", ws, "agreement"] as const,
  flagged: (ws: string) => ["review", ws, "flagged"] as const,
};

/** The queue, 50 records at a time: issue or request disagreements first, then the least
 * certain categories (IMP-59). */
export function useReviewQueue(ws: string | undefined, filters: ReviewFilters) {
  return useInfiniteQuery({
    queryKey: reviewKeys.queue(ws ?? "none", filters),
    queryFn: ({ pageParam, signal }) => api.reviewQueue(ws ?? "", filters, pageParam, signal),
    initialPageParam: 0,
    getNextPageParam: (last) => last.next_offset ?? undefined,
    enabled: Boolean(ws),
  });
}

/** Records excluded as spam or AI instructions, with the reason (IMP-67). */
export function useFlagged(ws: string) {
  return useQuery({
    queryKey: reviewKeys.flagged(ws),
    queryFn: ({ signal }) => api.flagged(ws, signal),
  });
}

export function useReviewItem(ws: string | undefined, id: string | null) {
  return useQuery({
    queryKey: reviewKeys.item(ws ?? "none", id ?? "none"),
    queryFn: ({ signal }) => api.reviewItem(ws ?? "", id ?? "", signal),
    enabled: Boolean(ws && id),
  });
}

/** Save a person's label as the record's next version; the queue and counts reload. */
export function useSaveLabel(ws: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: { recordId: string; label: LabelIn }) =>
      api.saveLabel(ws, input.recordId, input.label),
    onSuccess: (detail) => {
      client.setQueryData(reviewKeys.item(ws, detail.record_id), detail);
      void client.invalidateQueries({ queryKey: [...reviewKeys.all(ws), "queue"] });
      void client.invalidateQueries({ queryKey: insightsKeys.record(ws, detail.record_id) });
    },
  });
}

/** Agreement between labelling sheets (IMP-60): Cohen's kappa per field. */
export function useAgreement(ws: string | undefined) {
  return useQuery({
    queryKey: reviewKeys.agreement(ws ?? "none"),
    queryFn: ({ signal }) => api.reviewAgreement(ws ?? "", signal),
    enabled: Boolean(ws),
  });
}

/** Import one labelling sheet; the queue, records and agreement reload. */
export function useImportSheet(ws: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => api.importSheet(ws, file),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: reviewKeys.all(ws) });
    },
  });
}

/** Above this the fast classifier and the label disagree on issue or request (IMP-59). */
export const DISAGREES = 0.5;

/** "41%" for a probability, "<1%" when it would round to a misleading 0%, or null when the
 * score was not measured. */
export function formatAgreement(value: number | null): string | null {
  if (value === null) return null;
  if (value > 0 && value < 0.005) return "<1%";
  return `${String(Math.round(value * 100))}%`;
}
