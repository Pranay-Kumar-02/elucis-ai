import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { ApprovalInput } from "@/features/approvals/ApprovalPanel";
import { api } from "@/lib/api/endpoints";
import type { DocumentDetailOut, DocumentEditIn, PriorityKind } from "@/lib/api/types";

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

/** Approve or send back the version on screen; a refusal reloads it, as someone changed it. */
export function useDecideDocument(ws: string, doc: DocumentDetailOut) {
  const client = useQueryClient();
  const version = doc.current_version;
  return useMutation({
    mutationFn: (input: ApprovalInput) =>
      input.reason === undefined
        ? api.approveDocument(ws, doc.id, { version, acknowledged_claim_ids: input.acknowledged })
        : api.sendBackDocument(ws, doc.id, { version, reason: input.reason }),
    onSuccess: (saved) => {
      client.setQueryData(documentKeys.detail(ws, doc.id), saved);
      void client.invalidateQueries({ queryKey: documentKeys.list(ws), exact: true });
      void client.invalidateQueries({ queryKey: ["roadmaps", ws] }); // its cards show PRD status
    },
    onError: () => client.invalidateQueries({ queryKey: documentKeys.detail(ws, doc.id) }),
  });
}
