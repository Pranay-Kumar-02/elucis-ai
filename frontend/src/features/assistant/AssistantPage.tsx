import { Check, Loader2, MessageSquarePlus, SendHorizontal } from "lucide-react";
import { useState, type SyntheticEvent, type KeyboardEvent, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";

import { EmptyState } from "@/components/layout/EmptyState";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { AnswerCard, Statements } from "@/features/assistant/AnswerCard";
import { RECENT, recentFirst, starterQuestions } from "@/features/assistant/format";
import {
  useAsk,
  useChatFeedback,
  useChatMessages,
  useChatSessions,
  useCreateChat,
  type LiveAnswer,
} from "@/features/assistant/queries";
import { OpenRecordContext } from "@/features/insights/openRecord";
import { useRequests, useThemes } from "@/features/insights/queries";
import { RecordDrawer } from "@/features/insights/RecordDrawer";
import { usePriorities } from "@/features/priorities/queries";
import { useActiveWorkspace } from "@/features/workspaces/active";
import type { ChatMessageOut, RequestOut, ThemeOut } from "@/lib/api/types";
import { cn } from "@/lib/utils";

const MAX_QUESTION = 500;

function errorHint(code: string): string | undefined {
  if (code === "conflict") return "Wait for the previous answer to finish, then ask again.";
  if (code === "model_unavailable" || code === "network_error") {
    return "Check that Ollama is running on this machine, then ask again.";
  }
  return undefined;
}

function LiveCard({ live, onRetry }: { live: LiveAnswer; onRetry: () => void }) {
  const numbers = new Map<string, number>();
  for (const s of live.statements) {
    for (const c of s.citations)
      if (!numbers.has(c.record_id)) numbers.set(c.record_id, numbers.size + 1);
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

function Turn({ question, children }: { question: string; children: ReactNode }) {
  return (
    <section className="space-y-3">
      <h2 className="text-heading font-semibold text-ink">{question}</h2>
      {children}
    </section>
  );
}

function Conversation({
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
        <Turn key={t.key} question={t.question}>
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

function Composer({ disabled, onAsk }: { disabled: boolean; onAsk: (question: string) => void }) {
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
    <form onSubmit={submit} className="rounded-xl border bg-card p-3 shadow-sm">
      <label htmlFor="assistant-question" className="sr-only">
        Ask about this workspace
      </label>
      <Textarea
        id="assistant-question"
        rows={2}
        maxLength={MAX_QUESTION}
        placeholder="Ask about this workspace’s feedback, themes, requests, priorities or PRDs"
        className="resize-none border-0 shadow-none focus-visible:ring-0"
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
        <Button type="submit" size="sm" disabled={disabled || question.length < 2}>
          <SendHorizontal className="size-4" aria-hidden /> Ask
        </Button>
      </div>
    </form>
  );
}

function AssistantView({
  ws,
  themes,
  requests,
}: {
  ws: string;
  themes: ThemeOut[];
  requests: RequestOut[];
}) {
  const [params, setParams] = useSearchParams();
  const session = params.get("session");
  const sessions = useChatSessions(ws);
  const messages = useChatMessages(ws, session);
  const create = useCreateChat(ws);
  const { live, ask, dismiss, running } = useAsk(ws);
  const [openRecord, setOpenRecord] = useState<string | null>(null);
  const [lastQuestion, setLastQuestion] = useState<string | null>(null);
  const [allSessions, setAllSessions] = useState(false);

  const choose = (id: string | null) => {
    dismiss();
    setParams(id ? { session: id } : {});
  };

  const submit = async (question: string) => {
    setLastQuestion(question);
    let target = session;
    if (!target) {
      const created = await create.mutateAsync().catch(() => null);
      if (!created) return;
      target = created.id;
      setParams({ session: target });
    }
    await ask(target, question);
  };

  const history = messages.data?.items ?? [];
  const empty = !session || (messages.isSuccess && history.length === 0);
  const starters = starterQuestions(themes, requests);

  return (
    <OpenRecordContext.Provider value={setOpenRecord}>
      <RecordDrawer
        ws={ws}
        recordId={openRecord}
        onClose={() => {
          setOpenRecord(null);
        }}
      />
      <div className="grid gap-6 lg:grid-cols-[15rem_minmax(0,1fr)]">
        <aside aria-label="Conversations" className="min-w-0 space-y-3">
          <Button
            variant="outline"
            className="w-full justify-start"
            disabled={running}
            onClick={() => {
              choose(null);
            }}
          >
            <MessageSquarePlus className="size-4" aria-hidden /> New conversation
          </Button>
          {sessions.isPending && (
            // As tall as the recent list on small screens, where the list sits above the
            // conversation, so the conversation does not jump down when it arrives.
            <Skeleton className="h-24 w-full max-lg:h-76" aria-label="Loading conversations" />
          )}
          {sessions.isError && (
            <ErrorAlert
              error={sessions.error}
              title="Conversations could not load"
              onRetry={() => void sessions.refetch()}
            />
          )}
          {sessions.data && sessions.data.items.length > 0 && (
            <ul className="space-y-0.5">
              {recentFirst(sessions.data.items, session, allSessions).map((s) => (
                <li key={s.id}>
                  <button
                    type="button"
                    disabled={running}
                    aria-current={s.id === session ? "page" : undefined}
                    className={cn(
                      "w-full truncate rounded-md px-3 py-2 text-left text-small text-ink-2 hover:bg-muted disabled:opacity-60",
                      s.id === session && "bg-lagoon-tint font-medium text-lagoon",
                    )}
                    onClick={() => {
                      choose(s.id);
                    }}
                  >
                    {s.title ?? "Untitled conversation"}
                  </button>
                </li>
              ))}
            </ul>
          )}
          {sessions.data && sessions.data.items.length > RECENT && (
            <Button
              variant="ghost"
              size="sm"
              className="w-full justify-start text-ink-2"
              aria-expanded={allSessions}
              onClick={() => {
                setAllSessions((v) => !v);
              }}
            >
              {allSessions
                ? "Show fewer"
                : `Show ${(sessions.data.items.length - RECENT).toLocaleString()} more`}
            </Button>
          )}
        </aside>

        <div className="min-w-0 space-y-6">
          {session && messages.isPending && (
            <Skeleton className="h-40 w-full rounded-xl" aria-label="Loading the conversation" />
          )}
          {session && messages.isError && (
            <ErrorAlert
              error={messages.error}
              title="This conversation could not load"
              onRetry={() => void messages.refetch()}
            />
          )}
          {session && messages.data && (
            <Conversation ws={ws} session={session} messages={history} waiting={running} />
          )}
          {live && (
            <Turn question={live.question}>
              <LiveCard
                live={live}
                onRetry={() => {
                  if (lastQuestion) void submit(lastQuestion);
                }}
              />
            </Turn>
          )}
          {create.isError && (
            <ErrorAlert error={create.error} title="The conversation could not be started" />
          )}
          {empty && !live && (
            <section className="rounded-xl border bg-card p-5 sm:p-6">
              <h2 className="text-section font-semibold">Ask about this workspace</h2>
              <p className="mt-1 text-small text-ink-3">
                Every answer is built from this workspace’s latest analysis. Each claim cites the
                records it rests on, and every figure is computed from the database.
              </p>
              {starters.length > 0 && (
                <ul className="mt-4 flex flex-wrap gap-2" aria-label="Suggested questions">
                  {starters.map((q) => (
                    <li key={q}>
                      <button
                        type="button"
                        className="rounded-full border border-hairline bg-quote-paper px-3.5 py-1.5 text-left text-small text-ink hover:border-lagoon hover:text-lagoon"
                        onClick={() => void submit(q)}
                      >
                        {q}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}
          <Composer disabled={running || create.isPending} onAsk={(q) => void submit(q)} />
        </div>
      </div>
    </OpenRecordContext.Provider>
  );
}

/**
 * Assistant (CP-09, IMP-64): questions about the current workspace, answered from read-only
 * tools. Statements appear once they pass the checks; every claim cites records, quotes are
 * exact and figures come from the database. Viewers can use it: it only reads.
 */
export function AssistantPage() {
  const { active } = useActiveWorkspace();
  const ws = active?.workspace_id;
  const run = usePriorities(ws);
  const themes = useThemes(ws);
  const requests = useRequests(ws);

  const header = (
    <PageHeader
      title="Assistant"
      description="Ask about this workspace’s feedback. Answers cite the records they rest on, and say so plainly when the evidence is not there."
    />
  );

  if (!active || !ws) {
    return (
      <>
        {header}
        <div className="rounded-xl border bg-card">
          <EmptyState
            title="No workspace yet"
            description="The assistant answers from a workspace's analysed feedback. Create one, import feedback and run the analysis."
            action={
              <Button asChild>
                <Link to="/workspaces">Create a workspace</Link>
              </Button>
            }
          />
        </div>
      </>
    );
  }
  if (run.isPending || themes.isPending || requests.isPending) {
    return (
      <>
        {header}
        <Skeleton className="h-96 w-full rounded-xl" aria-label="Loading the assistant" />
      </>
    );
  }
  if (run.isError || themes.isError || requests.isError) {
    const failed = run.isError ? run : themes.isError ? themes : requests;
    return (
      <>
        {header}
        <ErrorAlert
          error={failed.error}
          title="The assistant could not load"
          onRetry={() => void failed.refetch()}
        />
      </>
    );
  }
  if (!run.data.run_id) {
    return (
      <>
        {header}
        <div className="rounded-xl border bg-card">
          <EmptyState
            title="No analysis yet"
            description="The assistant answers from the analysis. Import feedback and run it from the dashboard first."
            action={
              <Button asChild>
                <Link to="/">Go to the dashboard</Link>
              </Button>
            }
          />
        </div>
      </>
    );
  }
  return (
    <>
      {header}
      <AssistantView ws={ws} themes={themes.data.items} requests={requests.data.items} />
    </>
  );
}
