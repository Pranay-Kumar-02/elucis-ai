import { useRef, useState, type ReactNode, type SubmitEvent } from "react";

import { EvidenceChip, FactChip, PainBadge } from "@/components/evidence/Chips";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { GeneratePrdButton } from "@/features/documents/GeneratePrdButton";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDay } from "@/features/imports/labels";
import { UsageMetrics } from "@/features/metrics/UsageMetrics";
import { useRequestDetail, useThemeDetail } from "@/features/insights/queries";
import { EvidenceQuote, TrendLabel } from "@/features/insights/ThemeExplorer";
import { useSetEffort } from "@/features/priorities/queries";
import type { PriorityOut, ScoreInputOut } from "@/lib/api/types";
import { cn, scrollBehavior } from "@/lib/utils";

const MAX_WEEKS = 104;
const NO_FILTERS = {};

const originLabel: Record<ScoreInputOut["origin"], string> = {
  data: "From the data",
  person: "Estimated by a person",
  default: "Default, not estimated",
  usage: "From a linked usage metric",
};

const sourceLabel = (source: string) =>
  ({ review: "Reviews", ticket: "Tickets", feature_request: "Idea portal", transcript: "Calls" })[
    source
  ] ?? "Other";

export function KindBadge({ item }: { item: PriorityOut }) {
  return item.kind === "theme" ? (
    <PainBadge />
  ) : (
    <span className="inline-flex items-center rounded-full bg-accent-soft px-2.5 py-0.5 text-caption font-medium whitespace-nowrap text-accent-text">
      Feature request
    </span>
  );
}

function InputCard({
  name,
  input,
  value,
  children,
}: {
  name: string;
  input: ScoreInputOut;
  value: string;
  children?: ReactNode;
}) {
  return (
    <section className="rounded-xl border bg-card p-4" aria-label={name}>
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="text-small font-medium tracking-wide text-ink-3 uppercase">{name}</h3>
        <span
          className={cn(
            "text-caption whitespace-nowrap",
            input.origin === "default" ? "font-medium text-ink-2" : "text-ink-3",
          )}
        >
          {originLabel[input.origin]}
        </span>
      </div>
      <p className="mt-1 text-heading font-semibold text-ink tabular-nums">{value}</p>
      <ul className="mt-2 space-y-1 text-small text-ink-2">
        {input.reasons.map((r) => (
          <li key={r}>{r}</li>
        ))}
      </ul>
      {children}
    </section>
  );
}

function EffortEditor({
  item,
  save,
  onMoved,
}: {
  item: PriorityOut;
  /** Owned by the dossier: this editor remounts when the saved value changes. */
  save: ReturnType<typeof useSetEffort>;
  onMoved: (moves: Record<string, number>) => void;
}) {
  const [text, setText] = useState(String(item.effort.value));
  const [problem, setProblem] = useState<string | null>(null);
  const submit = (e: SubmitEvent<HTMLFormElement>) => {
    e.preventDefault();
    const weeks = Number(text);
    if (!text.trim() || !Number.isFinite(weeks) || weeks <= 0 || weeks > MAX_WEEKS) {
      setProblem(`Enter a number of weeks above 0 and up to ${String(MAX_WEEKS)}.`);
      return;
    }
    setProblem(null);
    save.mutate({ kind: item.kind, id: item.id, weeks }, { onSuccess: onMoved });
  };
  const inputId = `effort-${item.id}`;
  return (
    <form className="mt-3 space-y-2" onSubmit={submit} noValidate>
      <Label htmlFor={inputId}>Your estimate (person-weeks)</Label>
      <div className="flex flex-wrap items-center gap-2">
        <Input
          id={inputId}
          type="number"
          inputMode="decimal"
          step="0.5"
          min="0.5"
          max={MAX_WEEKS}
          className="w-28"
          value={text}
          aria-invalid={problem ? true : undefined}
          aria-describedby={problem ? `${inputId}-problem` : undefined}
          onChange={(e) => {
            setText(e.target.value);
          }}
        />
        <Button type="submit" size="sm" disabled={save.isPending}>
          {save.isPending ? "Saving…" : "Save"}
        </Button>
        {item.effort.origin === "person" && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            disabled={save.isPending}
            onClick={() => {
              save.mutate({ kind: item.kind, id: item.id, weeks: null }, { onSuccess: onMoved });
            }}
          >
            Use the default
          </Button>
        )}
      </div>
      {problem && (
        <p id={`${inputId}-problem`} className="text-small text-destructive">
          {problem}
        </p>
      )}
      {save.isError && <ErrorAlert error={save.error} title="The estimate was not saved" />}
      {item.effort.set_at && (
        <p className="text-caption text-ink-3">Last set {formatDay(item.effort.set_at)}.</p>
      )}
    </form>
  );
}

function Evidence({ ws, item }: { ws: string; item: PriorityOut }) {
  const theme = useThemeDetail(ws, item.id, NO_FILTERS, item.kind === "theme");
  const request = useRequestDetail(ws, item.id, NO_FILTERS, item.kind === "request");
  const detail = item.kind === "theme" ? theme : request;
  if (detail.isPending) return <Skeleton className="h-24 w-full" aria-label="Loading evidence" />;
  if (detail.isError) {
    return (
      <ErrorAlert
        error={detail.error}
        title="Evidence could not load"
        onRetry={() => void detail.refetch()}
      />
    );
  }
  const quotes = detail.data.evidence;
  return (
    <div className="space-y-3">
      <p className="text-small text-ink-3">
        {quotes.length === 0
          ? "No quotes available for this item."
          : `${String(quotes.length)} of ${item.record_count.toLocaleString()} records shown. Open any record to see it in full.`}
      </p>
      {quotes.map((q) => (
        <EvidenceQuote key={q.record_id} item={q} compact />
      ))}
    </div>
  );
}

/** One item's score, every input with its origin and reasons, and the evidence behind it. */
export function PriorityDossier({
  ws,
  item,
  formula,
  canEdit,
  onMoved,
  importId,
}: {
  ws: string;
  item: PriorityOut;
  /** The framework's formula in words (IMP-72). */
  formula: string;
  canEdit: boolean;
  /** Called with the items whose rank changed after the estimate was saved (FR-PRI-05). */
  onMoved: (moves: Record<string, number>) => void;
  /** The import the ranking is limited to, if any (IMP-83). */
  importId?: string | undefined;
}) {
  const evidenceRef = useRef<HTMLElement>(null);
  const save = useSetEffort(ws, importId);
  return (
    <article className="space-y-6" aria-labelledby={`priority-${item.id}`}>
      <header className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <KindBadge item={item} />
          <TrendLabel trend={item.trend} attention />
          {item.carried_over && (
            <span className="text-small text-ink-3">
              Carried over from previous run, with its effort and roadmap place
            </span>
          )}
        </div>
        <h2 id={`priority-${item.id}`} className="text-title font-semibold text-ink">
          {item.title}
        </h2>
        <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
          <p className="text-stat font-semibold text-ink tabular-nums">
            <span className="sr-only">Score </span>
            {item.score.toLocaleString()}
          </p>
          <p className="text-small text-ink-2">
            Rank {item.rank} · {formula}
          </p>
        </div>
        <p className="rounded-lg bg-background px-3 py-2 font-mono text-small text-ink-2">
          {item.formula}
        </p>
        <GeneratePrdButton kind={item.kind} id={item.id} />
      </header>

      <div className="grid gap-4 sm:grid-cols-2">
        <InputCard name="Reach" input={item.reach} value={item.reach.label}>
          <div className="mt-3 flex flex-wrap gap-2">
            {Object.entries(item.sources).map(([source, n]) => (
              <FactChip key={source}>
                {sourceLabel(source)} {n.toLocaleString()}
              </FactChip>
            ))}
            <EvidenceChip
              onClick={() => {
                evidenceRef.current?.scrollIntoView({ behavior: scrollBehavior(), block: "start" });
                evidenceRef.current?.focus();
              }}
            >
              See the evidence
            </EvidenceChip>
          </div>
        </InputCard>
        <InputCard
          name="Impact"
          input={item.impact}
          value={`${String(item.impact.value)} · ${item.impact.label}`}
        />
        <InputCard
          name="Confidence"
          input={item.confidence}
          value={`${String(Math.round(item.confidence.value * 100))}% · ${item.confidence.label}`}
        />
        <InputCard name="Effort" input={item.effort} value={item.effort.label}>
          {canEdit ? (
            <EffortEditor
              key={`${item.id}-${String(item.effort.value)}`}
              item={item}
              save={save}
              onMoved={onMoved}
            />
          ) : (
            <p className="mt-3 text-small text-ink-3">
              Editors and Owners can change the estimate.
            </p>
          )}
        </InputCard>
        {item.ease && <InputCard name="Ease" input={item.ease} value={item.ease.label} />}
      </div>

      <UsageMetrics ws={ws} item={item} canEdit={canEdit} />

      <section
        ref={evidenceRef}
        tabIndex={-1}
        aria-labelledby={`evidence-${item.id}`}
        className="space-y-3 outline-none"
      >
        <h3 id={`evidence-${item.id}`} className="text-section font-semibold">
          Evidence
        </h3>
        <Evidence ws={ws} item={item} />
      </section>
    </article>
  );
}
