import { Check, Loader2, SendHorizontal } from "lucide-react";
import { useState, type KeyboardEvent, type ReactNode, type SyntheticEvent } from "react";

import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { AnswerCard, Statements } from "@/features/assistant/AnswerCard";
import { evidenceKey, readQuestion } from "@/features/assistant/format";
import { useChatFeedback, type LiveAnswer } from "@/features/assistant/queries";
import type { ChatAnswer, ChatMessageOut } from "@/lib/api/types";

/** The conversation pieces shared by the Assistant page and the side panel (IMP-81). */
const MAX_QUESTION = 500;

function errorHint(code: string): string | undefined {
  if (code === "conflict") return "Wait for the previous answer to finish, then ask again.";
  if (code === "model_unavailable" || code === "network_error") {
    return "Check that Ollama is running on this machine, then ask again.";
  }
  return undefined;
}

export function LiveCard({ live, onRetry }: { live: LiveAnswer; onRetry: () => void }) {
  const numbers = new Map<string, number>();
  for (const s of live.statements) {
    for (const c of s.citations)
      if (!numbers.has(evidenceKey(c))) numbers.set(evidenceKey(c), numbers.size + 1);
  }
  if (live.error) {
    const hint = errorHint(live.error.code);
    return (
      <ErrorAlert
        error={live.error}
        title={
          live.error.code === "conflict"
            ? "The previous question is still running"
            : "The answer could not be written"
        }
        {...(hint && { hint })}
        {...(live.error.code !== "conflict" && { onRetry })}
      />
    );
  }
  return (
    <article className="space-y-4 rounded-xl border bg-card p-5 sm:p-6" aria-busy="true">
      <p className="flex items-center gap-2 text-small text-ink-2" role="status" aria-live="polite">
        <Loader2 className="size-4 animate-spin text-lagoon" aria-hidden />
        {live.status}…
      </p>
      {live.steps.length > 0 && (
        <ul className="space-y-1 text-small text-ink-3">
          {live.steps.map((step, i) => (
            <li key={`${step}-${String(i)}`} className="flex items-center gap-2">
              <Check className="size-3.5 text-success" aria-hidden /> {step}
            </li>
          ))}
        </ul>
      )}
      {live.statements.length > 0 && <Statements statements={live.statements} numbers={numbers} />}
    </article>
  );
}

/** A question as the person typed it and, when a name was misspelt, how it was read. */
export function Turn({
  question,
  readAs,
  children,
}: {
  question: string;
  readAs?: ChatAnswer["read_as"];
  children: ReactNode;
}) {
  const read = readQuestion(question, readAs);
  return (
    <section className="space-y-3">
      <h2 className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-sm border border-hairline-strong bg-lagoon-tint px-4 py-2.5 text-body font-normal break-words text-ink">
        {question}
      </h2>
      {read && <p className="text-small text-ink-3">Read as: {read}</p>}
      {children}
    </section>
  );
}

export function Conversation({
  ws,
  session,
  messages,
  waiting,
}: {
  ws: string;
  session: string;
  messages: ChatMessageOut[];
  /** A question is being answered: its stored question is shown by the live card. */
  waiting: boolean;
}) {
  const feedback = useChatFeedback(ws, session);
  const turns: { question: string; answer: ChatMessageOut | null; key: string }[] = [];
  for (const m of messages) {
    if (m.role === "user") turns.push({ question: m.content, answer: null, key: m.id });
    else {
      const last = turns.at(-1);
      if (last && !last.answer) last.answer = m;
    }
  }
  if (waiting && turns.at(-1)?.answer === null) turns.pop();
  return (
    <>
      {turns.map((t) => (
        <Turn key={t.key} question={t.question} readAs={t.answer?.answer?.read_as}>
          {t.answer?.answer ? (
            <AnswerCard
              answer={t.answer.answer}
              feedback={t.answer.feedback}
              feedbackBusy={feedback.isPending}
              onFeedback={(value) => {
                if (t.answer) feedback.mutate({ message: t.answer.id, feedback: value });
              }}
            />
          ) : (
            !t.answer && (
              <p className="rounded-xl border border-dashed px-5 py-4 text-small text-ink-3">
                No answer was stored for this question.
              </p>
            )
          )}
        </Turn>
      ))}
    </>
  );
}

export function Composer({
  disabled,
  onAsk,
  id = "assistant-question",
}: {
  disabled: boolean;
  onAsk: (question: string) => void;
  /** Unique per page: the page and the side panel can both hold a composer. */
  id?: string;
}) {
  const [text, setText] = useState("");
  const question = text.trim();
  const submit = (e?: SyntheticEvent) => {
    e?.preventDefault();
    if (disabled || question.length < 2) return;
    onAsk(question);
    setText("");
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  };
  return (
    <form onSubmit={submit} className="rounded-xl border bg-card p-3 focus-within:border-ink-3">
      <label htmlFor={id} className="sr-only">
        Ask about this workspace
      </label>
      <Textarea
        id={id}
        rows={2}
        maxLength={MAX_QUESTION}
        placeholder="Ask about this workspace’s feedback, themes, requests, priorities or PRDs"
        className="resize-none border-0 bg-transparent shadow-none focus-visible:ring-0"
        value={text}
        onChange={(e) => {
          setText(e.target.value);
        }}
        onKeyDown={onKey}
      />
      <div className="flex items-center justify-between gap-3 pt-2">
        <p className="text-caption text-ink-3">
          Answers use only this workspace’s records, each claim cited.
        </p>
        <Button
          type="submit"
          variant="assistant"
          size="sm"
          disabled={disabled || question.length < 2}
        >
          <SendHorizontal className="size-4" aria-hidden /> Ask
        </Button>
      </div>
    </form>
  );
}
