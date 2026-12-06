import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useRef, useState } from "react";

import { ApiError } from "@/lib/api/client";
import { api } from "@/lib/api/endpoints";
import type { ChatEvent, ChatStatement } from "@/lib/api/types";

export const chatKeys = {
  sessions: (ws: string) => ["chat", ws, "sessions"] as const,
  messages: (ws: string, session: string) => ["chat", ws, "messages", session] as const,
};

export function useChatSessions(ws: string | undefined) {
  return useQuery({
    queryKey: chatKeys.sessions(ws ?? "none"),
    queryFn: ({ signal }) => api.chatSessions(ws ?? "", signal),
    enabled: Boolean(ws),
  });
}

export function useChatMessages(ws: string, session: string | null) {
  return useQuery({
    queryKey: chatKeys.messages(ws, session ?? "none"),
    queryFn: ({ signal }) => api.chatMessages(ws, session ?? "", signal),
    enabled: Boolean(session),
  });
}

export function useChatFeedback(ws: string, session: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: { message: string; feedback: "helpful" | "incorrect" }) =>
      api.chatFeedback(ws, input.message, input.feedback),
    onSettled: () => client.invalidateQueries({ queryKey: chatKeys.messages(ws, session) }),
  });
}

/** What the person sees while an answer is being written: live steps and checked statements. */
export interface LiveAnswer {
  question: string;
  status: string;
  steps: string[];
  statements: ChatStatement[];
  error: ApiError | null;
}

/**
 * Ask a question and follow the stream. Steps and statements appear as the server sends
 * them; every statement has already passed the checks. When the answer (or an error) is
 * stored, the history is read again and the live view gives way to the stored message.
 */
export function useAsk(ws: string) {
  const client = useQueryClient();
  const [live, setLive] = useState<LiveAnswer | null>(null);
  const controller = useRef<AbortController | null>(null);

  const ask = useCallback(
    async (session: string, question: string) => {
      controller.current?.abort();
      const abort = new AbortController();
      controller.current = abort;
      setLive({ question, status: "Sending the question", steps: [], statements: [], error: null });
      const update = (change: (prev: LiveAnswer) => LiveAnswer) => {
        setLive((prev) => (prev ? change(prev) : prev));
      };
      const refresh = async () => {
        await Promise.all([
          client.invalidateQueries({ queryKey: chatKeys.messages(ws, session) }),
          client.invalidateQueries({ queryKey: chatKeys.sessions(ws) }),
        ]);
      };
      try {
        await api.ask(
          ws,
          session,
          question,
          (raw) => {
            const e = raw as ChatEvent;
            if (e.event === "status") update((p) => ({ ...p, status: e.data.label }));
            else if (e.event === "tool") {
              update((p) => ({ ...p, status: e.data.label, steps: [...p.steps, e.data.label] }));
            } else if (e.event === "statement") {
              update((p) => ({ ...p, statements: [...p.statements, e.data] }));
            }
          },
          abort.signal,
        );
        await refresh();
        setLive(null);
      } catch (cause) {
        if (abort.signal.aborted) return;
        const error =
          cause instanceof ApiError
            ? cause
            : new ApiError(0, "network_error", "The answer stopped arriving.");
        await refresh();
        update((p) => ({ ...p, error }));
      }
    },
    [client, ws],
  );

  const dismiss = useCallback(() => {
    setLive(null);
  }, []);

  return { live, ask, dismiss, running: live !== null && live.error === null };
}

/** A new conversation, created on the first question. */
export function useCreateChat(ws: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => api.createChatSession(ws),
    onSuccess: () => client.invalidateQueries({ queryKey: chatKeys.sessions(ws) }),
  });
}
