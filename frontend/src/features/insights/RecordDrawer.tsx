import { ChevronRight, X } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { Link } from "react-router";

import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { canHighlight } from "@/components/evidence/highlight";
import { PullQuote } from "@/components/evidence/PullQuote";
import { categoryLabels } from "@/features/analysis/queries";
import { filteredLabels, formatDay, piiLabels } from "@/features/imports/labels";
import { useRecordDetail } from "@/features/insights/queries";
import { sourceTypes } from "@/features/sources/fields";
import { DeleteRecord } from "@/features/deletion/DeleteRecord";
import { useActiveWorkspace } from "@/features/workspaces/active";
import type { RecordDetailOut } from "@/lib/api/types";

const sentimentLabels: Record<string, string> = {
  positive: "Positive",
  neutral: "Neutral",
  negative: "Negative",
  mixed: "Mixed",
};
/** Says who labelled the record, so a classifier label is never shown as the AI model's. */
const labelMethods: Record<string, string> = {
  classifier: "Fast classifier, from labelled examples",
  llm: "Local AI model",
  human: "A person",
};

const sourceLabel = (v: string) => sourceTypes.find((t) => t.value === v)?.label ?? v;

function Facts({ title, items }: { title: string; items: [string, ReactNode][] }) {
  const shown = items.filter(([, v]) => v !== null && v !== undefined && v !== "");
  if (shown.length === 0) return null;
  return (
    <section className="space-y-2">
      <h3 className="text-small font-semibold text-ink">{title}</h3>
      <dl className="grid grid-cols-[8rem_minmax(0,1fr)] gap-x-4 gap-y-2 text-small">
        {shown.map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-ink-3">{label}</dt>
            <dd className="break-words text-ink">{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

function RecordBody({ record }: { record: RecordDetailOut }) {
  const pii = Object.entries(record.pii_counts).filter(([, n]) => n > 0);
  // Marked only when the cited words are really in the text (API-27, IMP-69).
  const phrase = record.cited_phrase;
  const cited =
    record.processed_text && canHighlight(record.processed_text, phrase) ? (phrase ?? null) : null;
  return (
    <div className="space-y-6">
      {record.processed_text === null ? (
        <p className="rounded-xl border border-dashed border-input px-4 py-3 text-small text-ink-3">
          This record's text isn't shown because its personal data could not be masked.
        </p>
      ) : (
        <PullQuote
          compact
          className="whitespace-pre-line"
          text={record.processed_text}
          highlight={cited}
          caption={
            <>
              {sourceLabel(record.source_type)}
              {record.occurred_at && <> · {formatDay(record.occurred_at)}</>}
              {record.rating !== null && <> · {record.rating} of 5 stars</>} ·{" "}
              {record.customer_ref ?? "Unknown customer"} · personal data masked
              {cited && (
                <>
                  {" "}
                  · <span className="font-medium text-ink-2">Cited in the theme name</span>
                </>
              )}
            </>
          }
        />
      )}

      {!record.analysable && (
        <div className="space-y-1">
          <Badge variant="warning">
            Not analysed
            {record.exclusion_reason &&
              `: ${filteredLabels[record.exclusion_reason] ?? record.exclusion_reason}`}
          </Badge>
          {record.spam_reason && (
            <p className="text-small text-ink-2">Flagged for {record.spam_reason}.</p>
          )}
        </div>
      )}

      <Facts
        title="Analysis"
        items={[
          ["Type", record.category && (categoryLabels[record.category] ?? record.category)],
          [
            "Sentiment",
            record.sentiment && (sentimentLabels[record.sentiment] ?? record.sentiment),
          ],
          [
            "Labelled by",
            record.label_method ? (labelMethods[record.label_method] ?? record.label_method) : null,
          ],
          [
            "Confidence",
            record.confidence !== null ? `${String(Math.round(record.confidence * 100))}%` : null,
          ],
          [
            "Reviewed by a person",
            record.human_label
              ? `${categoryLabels[record.human_label.category] ?? record.human_label.category}, ${
                  sentimentLabels[record.human_label.sentiment] ?? record.human_label.sentiment
                } (version ${String(record.human_label.version)}, ${record.human_label.decision})`
              : null,
          ],
          ["Theme", record.theme_name],
          ["Request", record.request_title],
          [
            "Status",
            record.run_status === "near_duplicate"
              ? "Near-duplicate of another record"
              : record.run_status === null
                ? "Not in the current analysis"
                : null,
          ],
        ]}
      />
      <Facts
        title="Where it came from"
        items={[
          ["File", record.source_filename],
          ["Row", record.row_number.toLocaleString()],
          ["Record ID", record.source_record_id],
          ["Product version", record.product_version],
          ["Customer", record.identity_known ? record.customer_ref : "Not in the file"],
          [
            "Masked",
            pii.length > 0
              ? pii.map(([type, n]) => `${piiLabels[type] ?? type}: ${String(n)}`).join(", ")
              : "No personal data found",
          ],
          ["Duplicate of", record.duplicate_of && `E-${record.duplicate_of.slice(0, 6)}`],
        ]}
      />
      {record.raw_text !== null && (
        <details className="group rounded-xl border px-4 py-3">
          <summary className="flex cursor-pointer list-none items-center gap-1 text-small font-medium [&::-webkit-details-marker]:hidden">
            <ChevronRight
              className="size-4 transition-transform duration-150 group-open:rotate-90"
              aria-hidden
            />
            Original text (Owners only)
          </summary>
          <p className="mt-2 text-small break-words whitespace-pre-wrap text-muted-foreground">
            {record.raw_text}
          </p>
        </details>
      )}
    </div>
  );
}

/**
 * The evidence drawer (API-27): the full record behind a quote, with its labels, theme and
 * where it came from. A native modal dialog, so focus is trapped, Escape closes it and focus
 * returns to the quote that opened it.
 */
export function RecordDrawer({
  ws,
  recordId,
  onClose,
}: {
  ws: string;
  recordId: string | null;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const record = useRecordDetail(ws, recordId);
  const owner = useActiveWorkspace().active?.role === "owner";

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (recordId && !dialog.open) dialog.showModal();
    if (!recordId && dialog.open) dialog.close();
  }, [recordId]);

  return (
    <dialog
      ref={ref}
      aria-labelledby="record-heading"
      onClose={onClose}
      onClick={(e) => {
        if (e.target === ref.current) onClose(); // a click on the backdrop
      }}
      className="fixed inset-y-0 right-0 left-auto m-0 h-full max-h-none w-[32rem] max-w-full border-l bg-card p-0 text-card-foreground backdrop:bg-ink/35 open:animate-in open:fade-in-0 open:slide-in-from-right-8 dark:backdrop:bg-black/60"
    >
      <div className="flex h-full flex-col">
        <header className="flex items-start justify-between gap-4 border-b px-6 py-5">
          <div>
            <h2 id="record-heading" className="text-heading font-semibold">
              Feedback record
            </h2>
            {recordId && <p className="text-small text-ink-3">Record E-{recordId.slice(0, 6)}</p>}
            {recordId && owner && (
              <Link
                to={`/settings/observability?record=${recordId}`}
                className="text-small text-lagoon underline-offset-2 hover:underline"
                onClick={onClose}
              >
                Trace this record
              </Link>
            )}
          </div>
          <Button variant="ghost" size="icon" aria-label="Close" onClick={onClose}>
            <X />
          </Button>
        </header>
        <div className="flex-1 overflow-y-auto px-6 py-5">
          {record.isPending && recordId && (
            <div className="space-y-3" aria-label="Loading the record">
              <Skeleton className="h-24 w-full" />
              <Skeleton className="h-4 w-2/3" />
              <Skeleton className="h-32 w-full" />
            </div>
          )}
          {record.isError && (
            <ErrorAlert
              error={record.error}
              title="This record could not load"
              onRetry={() => void record.refetch()}
            />
          )}
          {record.data && <RecordBody record={record.data} />}
          {record.data && owner && recordId && (
            <div className="mt-8 border-t pt-5">
              <DeleteRecord key={recordId} ws={ws} recordId={recordId} onDeleted={onClose} />
            </div>
          )}
        </div>
      </div>
    </dialog>
  );
}
