import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { insightsKeys } from "@/features/insights/queries";
import { api } from "@/lib/api/endpoints";

/** Read only when the Owner opens the confirmation, so a viewer of the page never asks. */
export function useRecordImpact(ws: string, recordId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["deletion", ws, "record", recordId] as const,
    queryFn: ({ signal }) => api.recordDeletionImpact(ws, recordId, signal),
    enabled,
    staleTime: 0,
    gcTime: 0,
  });
}

export function useImportImpact(ws: string, importId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["deletion", ws, "import", importId] as const,
    queryFn: ({ signal }) => api.importDeletionImpact(ws, importId, signal),
    enabled,
    staleTime: 0,
    gcTime: 0,
  });
}

/** A deletion changes counts, themes, documents and answers: every cached view is refetched. */
export function useDeleteRecord(ws: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (recordId: string) => api.deleteRecord(ws, recordId),
    onSuccess: (_out, recordId) => {
      // The record and its impact are gone: drop them rather than ask again (a 404).
      client.removeQueries({ queryKey: insightsKeys.record(ws, recordId) });
      client.removeQueries({ queryKey: ["deletion", ws] });
      // Not awaited: the panel closes at once and the views refresh behind it (awaiting every
      // refetch kept a heavy page's panel open for many seconds).
      void client.invalidateQueries();
    },
  });
}

export function useRemoveImport(ws: string, importId: string) {
  // One key for the confirmation, so a repeated click never queues a second removal.
  const [key] = useState(() => crypto.randomUUID());
  const client = useQueryClient();
  return useMutation({
    mutationFn: (confirmName: string) => api.removeImport(ws, importId, confirmName, key),
    onSuccess: () => client.invalidateQueries({ queryKey: ["imports", ws] }),
  });
}
