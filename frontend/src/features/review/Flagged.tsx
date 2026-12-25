import { ShieldAlert } from "lucide-react";
import { useState } from "react";

import { PullQuote } from "@/components/evidence/PullQuote";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Button } from "@/components/ui/button";
import { formatDay } from "@/features/imports/labels";
import { RecordDrawer } from "@/features/insights/RecordDrawer";
import { useFlagged } from "@/features/review/queries";

/** Records the spam rules excluded (IMP-67): kept and viewable, analysed nowhere. */
export function FlaggedRecords({ ws }: { ws: string }) {
  const flagged = useFlagged(ws);
  const [open, setOpen] = useState<string | null>(null);
  if (flagged.isError) {
    return (
      <ErrorAlert
        error={flagged.error}
        title="Flagged records could not load"
        onRetry={() => void flagged.refetch()}
      />
    );
  }
  if (!flagged.data || flagged.data.total === 0) return null;
  const { items, total } = flagged.data;
  return (
    <section aria-labelledby="flagged-heading" className="mb-4 rounded-xl border bg-card">
      <details>
        <summary className="flex cursor-pointer items-center gap-2 p-4 select-none">
          <ShieldAlert className="size-4 text-warning" aria-hidden />
          <h2 id="flagged-heading" className="font-semibold">
            Flagged as spam or AI instructions ({total.toLocaleString()})
          </h2>
        </summary>
        <div className="space-y-3 border-t p-4">
          <p className="text-small text-ink-2">
            These records are stored and can be opened, but are left out of themes, request groups,
            priorities, PRDs and the Assistant. Each shows what the rules found.
          </p>
          <ul className="grid gap-3 lg:grid-cols-2">
            {items.map((item) => (
              <li key={item.record_id}>
                <PullQuote
                  compact
                  clamp
                  text={item.text ?? "No masked text"}
                  caption={
                    <>
                      <span className="font-medium text-ink-2">{item.reason ?? "Spam"}</span>
                      {item.occurred_at && <> · {formatDay(item.occurred_at)}</>}
                    </>
                  }
                  action={
                    <Button
                      variant="ghost"
                      size="sm"
                      className="-mr-2 font-medium text-accent-text"
                      onClick={() => {
                        setOpen(item.record_id);
                      }}
                    >
                      Open record
                    </Button>
                  }
                />
              </li>
            ))}
          </ul>
          {total > items.length && (
            <p className="text-caption text-ink-3">
              Showing the {items.length.toLocaleString()} highest-scoring of{" "}
              {total.toLocaleString()}.
            </p>
          )}
        </div>
      </details>
      <RecordDrawer
        ws={ws}
        recordId={open}
        onClose={() => {
          setOpen(null);
        }}
      />
    </section>
  );
}
