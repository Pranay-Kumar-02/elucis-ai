import { ExternalLink, MessageSquarePlus, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";

import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Button } from "@/components/ui/button";
import { NativeSelect } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { product } from "@/config/product";
import { Composer, Conversation, LiveCard, Turn } from "@/features/assistant/Chat";
import { starterQuestions } from "@/features/assistant/format";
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

/** The panel's conversation per workspace, kept across pages and reloads. */
const storeKey = (ws: string) => `elucis.assistantSession.${ws}`;

function readStored(ws: string): string | null {
  try {
    return window.localStorage.getItem(storeKey(ws));
  } catch {
    return null;
  }
}

function writeStored(ws: string, session: string | null) {
  try {
    if (session) window.localStorage.setItem(storeKey(ws), session);
    else window.localStorage.removeItem(storeKey(ws));
  } catch {
    // Storage can be off (private mode); the panel then starts a new conversation.
  }
}

function Body({ ws }: { ws: string }) {
  const run = usePriorities(ws);
  const themes = useThemes(ws);
  const requests = useRequests(ws);
  const sessions = useChatSessions(ws);
  const [chosen, setChosen] = useState<string | null>(() => readStored(ws));
  // A stored conversation that is gone (deleted, another account) is forgotten.
  const known = sessions.data?.items.some((s) => s.id === chosen) ?? false;
  const session = sessions.data && !known ? null : chosen;
  const messages = useChatMessages(ws, session);
  const create = useCreateChat(ws);
  const { live, ask, dismiss, running } = useAsk(ws);
  const [lastQuestion, setLastQuestion] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);

  const choose = (id: string | null) => {
    dismiss();
    setChosen(id);
    writeStored(ws, id);
  };

  const submit = async (question: string) => {
    setLastQuestion(question);
    let target = session;
    if (!target) {
      const created = await create.mutateAsync().catch(() => null);
      if (!created) return;
      target = created.id;
      choose(target);
    }
    await ask(target, question);
  };

  const history = messages.data?.items ?? [];
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [history.length, live?.statements.length, live?.status]);

  if (run.isPending || themes.isPending || requests.isPending || sessions.isPending) {
    return (
      <div className="space-y-3 p-5" aria-label="Loading the assistant">
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-40 w-full rounded-xl" />
      </div>
    );
  }
  const failed = [run, themes, requests, sessions].find((q) => q.isError);
  if (failed?.error) {
    return (
      <div className="p-5">
        <ErrorAlert
          error={failed.error}
          title="The assistant could not load"
          onRetry={() => void failed.refetch()}
        />
      </div>
    );
  }
  if (!run.data?.run_id) {
    return (
      <div className="space-y-3 p-5 text-small text-ink-2">
        <p>The assistant answers from the analysis. Import feedback and run it first.</p>
        <Button asChild variant="outline" size="sm">
          <Link to="/">Go to the dashboard</Link>
        </Button>
      </div>
    );
  }
  const items = sessions.data?.items ?? [];
  const empty = !session || (messages.isSuccess && history.length === 0);
  const starters = starterQuestions(themes.data?.items ?? [], requests.data?.items ?? []).slice(
    0,
    4,
  );

  return (
    <>
      <div className="flex items-center gap-2 border-b px-5 py-3">
        <div className="min-w-0 flex-1">
          <label htmlFor="assistant-panel-session" className="sr-only">
            Conversation
          </label>
          <NativeSelect
            id="assistant-panel-session"
            className="h-9 text-small"
            value={session ?? ""}
            disabled={running}
            onChange={(e) => {
              choose(e.target.value || null);
            }}
          >
            <option value="">New conversation</option>
            {items.map((s) => (
              <option key={s.id} value={s.id}>
                {s.title ?? "Untitled conversation"}
              </option>
            ))}
          </NativeSelect>
        </div>
        <Button
          variant="outline"
          size="icon"
          aria-label="New conversation"
          disabled={running || !session}
          onClick={() => {
            choose(null);
          }}
        >
          <MessageSquarePlus className="size-4" aria-hidden />
        </Button>
      </div>
      <div className="flex-1 space-y-5 overflow-y-auto px-5 py-4">
        {session && messages.isPending && (
          <Skeleton className="h-32 w-full rounded-xl" aria-label="Loading the conversation" />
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
          <section className="space-y-3">
            <p className="text-small text-ink-3">
              Ask about this workspace. Each claim cites the records it rests on, and every figure
              comes from the database. Typos are fine.
            </p>
            {starters.length > 0 && (
              <ul className="flex flex-wrap gap-2" aria-label="Suggested questions">
                {starters.map((q) => (
                  <li key={q}>
                    <button
                      type="button"
                      className="rounded-full border border-hairline bg-surface-2 px-3 py-1.5 text-left text-small text-ink hover:border-accent hover:text-accent-text"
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
        <div ref={end} />
      </div>
      <div className="border-t p-3">
        <Composer
          id="assistant-panel-question"
          disabled={running || create.isPending}
          onAsk={(q) => void submit(q)}
        />
      </div>
    </>
  );
}

/**
 * The Assistant in a side panel (IMP-81). A native modal dialog: focus moves into it, Escape
 * or the backdrop closes it, and focus returns to the button. Closing keeps the
 * conversation; an answer being written keeps streaming into it.
 */
export function AssistantPanel({
  ws,
  open,
  onClose,
}: {
  ws: string;
  open: boolean;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [openRecord, setOpenRecord] = useState<string | null>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  return (
    <OpenRecordContext.Provider value={setOpenRecord}>
      <dialog
        ref={ref}
        aria-labelledby="assistant-panel-heading"
        onClose={onClose}
        onClick={(e) => {
          if (e.target === ref.current) onClose();
        }}
        className="fixed inset-y-0 right-0 left-auto m-0 h-full max-h-none w-[34rem] max-w-full border-l bg-panel p-0 text-card-foreground backdrop:bg-ink/35 open:animate-slide-panel dark:backdrop:bg-black/60"
      >
        <div className="flex h-full flex-col">
          <header className="flex items-center justify-between gap-3 border-b bg-card px-5 py-3">
            <div className="flex min-w-0 flex-wrap items-baseline gap-x-2.5">
              <h2 id="assistant-panel-heading" className="text-heading font-semibold">
                Ask {product.shortName}
              </h2>
              <p className="text-small text-ink-2">Answers only from this workspace</p>
            </div>
            <div className="flex shrink-0 items-center gap-1">
              <Button asChild variant="ghost" size="sm">
                <Link to="/assistant" onClick={onClose}>
                  Full page <ExternalLink className="size-3.5" aria-hidden />
                </Link>
              </Button>
              <Button
                variant="ghost"
                size="icon"
                aria-label="Close the Assistant"
                onClick={onClose}
              >
                <X />
              </Button>
            </div>
          </header>
          {open && <Body ws={ws} />}
        </div>
      </dialog>
      <RecordDrawer
        ws={ws}
        recordId={openRecord}
        onClose={() => {
          setOpenRecord(null);
        }}
      />
    </OpenRecordContext.Provider>
  );
}
