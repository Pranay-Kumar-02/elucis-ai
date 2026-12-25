import { MessageSquarePlus } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import { EmptyState } from "@/components/layout/EmptyState";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Composer, Conversation, LiveCard, Turn } from "@/features/assistant/Chat";
import { RECENT, recentFirst, starterQuestions } from "@/features/assistant/format";
import {
  useAsk,
  useChatMessages,
  useChatSessions,
  useCreateChat,
} from "@/features/assistant/queries";
import { OpenRecordContext } from "@/features/insights/openRecord";
import { useRequests, useThemes } from "@/features/insights/queries";
import { RecordDrawer } from "@/features/insights/RecordDrawer";
import { usePriorities } from "@/features/priorities/queries";
import { useActiveWorkspace } from "@/features/workspaces/active";
import type { RequestOut, ThemeOut } from "@/lib/api/types";
import { cn } from "@/lib/utils";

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
                      s.id === session && "bg-accent-soft font-medium text-accent-text",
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
                        className="rounded-full border border-hairline bg-surface-2 px-3.5 py-1.5 text-left text-small text-ink hover:border-accent hover:text-accent-text"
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
