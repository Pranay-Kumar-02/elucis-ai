import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api/endpoints";
import type { DocumentEditIn, PriorityKind } from "@/lib/api/types";

/** How often a PRD being written is checked again. */
const WRITING_POLL_MS = 3000;

export const documentKeys = {
  list: (ws: string) => ["documents", ws] as const,
  detail: (ws: string, id: string) => ["documents", ws, id] as const,
};

export function useDocuments(ws: string | undefined) {
  return useQuery({
    queryKey: documentKeys.list(ws ?? "none"),
    queryFn: ({ signal }) => api.documents(ws ?? "", signal),
    enabled: Boolean(ws),
    refetchInterval: (q) =>
      q.state.data?.items.some((d) => d.status === "generating") ? WRITING_POLL_MS : false,
  });
}

export function useDocument(ws: string, id: string) {
  return useQuery({
    queryKey: documentKeys.detail(ws, id),
    queryFn: ({ signal }) => api.document(ws, id, signal),
    refetchInterval: (q) =>
      q.state.data?.status === "generating" || q.state.data?.stories_status === "writing"
        ? WRITING_POLL_MS
        : false,
  });
}

export function useStartPrd(ws: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: { kind: PriorityKind; id: string; stories?: boolean }) =>
      api.startPrd(ws, input.kind, input.id, input.stories),
    onSettled: () => client.invalidateQueries({ queryKey: ["documents", ws] }),
  });
}

export function useStartStories(ws: string, id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => api.startStories(ws, id),
    onSettled: () => client.invalidateQueries({ queryKey: documentKeys.detail(ws, id) }),
  });
}

export function useSaveDocument(ws: string, id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: DocumentEditIn) => api.saveDocument(ws, id, body),
    onSuccess: (doc) => {
      client.setQueryData(documentKeys.detail(ws, id), doc);
      // Exact: the list key is a prefix of this document's own key, already up to date.
      void client.invalidateQueries({ queryKey: documentKeys.list(ws), exact: true });
    },
  });
}
