import { ChevronRight, ThumbsDown, ThumbsUp } from "lucide-react";
import { Link } from "react-router";

import { CitationChip } from "@/components/evidence/Chips";
import { PullQuote } from "@/components/evidence/PullQuote";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { formatDay } from "@/features/imports/labels";
import { useOpenRecord } from "@/features/insights/openRecord";
import { evidenceKey, quoteNumbers } from "@/features/assistant/format";
import { DeletedChip } from "@/components/evidence/Chips";
import { DeletedQuote } from "@/components/evidence/DeletedQuote";
import { WeeklyChart } from "@/features/insights/WeeklyChart";
import { sourceTypes } from "@/features/sources/fields";
import type { ChatAnswer, ChatChart, ChatEvidence, ChatLink, ChatStatement } from "@/lib/api/types";
import { tokensText } from "@/components/usage/format";
import { cn } from "@/lib/utils";

const sourceLabel = (v: string) => sourceTypes.find((t) => t.value === v)?.label ?? v;

const toolLabels: Record<string, string> = {
  search_records: "Searched records",
  count_records: "Counted records",
  list_themes: "Listed themes",
  get_theme: "Read a theme",
  list_request_groups: "Listed request groups",
  get_request_group: "Read a request group",
  get_priorities: "Read priorities",
  get_prd: "Read a PRD",
};

const outcomeLabels: Record<string, string> = {
  ok: "done",
  invalid_args: "refused: invalid arguments",
  refused: "refused: unknown tool",
  duplicate: "skipped: already asked",
  error: "failed",
};

const num = new Intl.NumberFormat("en");

const callLabels: Record<string, string> = {
  EMBED: "Embedded a search phrase",
  "CP-09/plan": "Chose what to read",
  "CP-09/answer": "Wrote the answer",
  "CP-09/fix": "Fixed statements that failed the checks",
};

const seconds = (ms: number) =>
  ms < 100 ? `${String(Math.round(ms))} ms` : `${(ms / 1000).toFixed(1)} s`;

/** Statements as one paragraph, each followed by chips for the records it cites. */
export function Statements({
  statements,
  numbers,
}: {
  statements: ChatStatement[];
  numbers: Map<string, number>;
}) {
  const openRecord = useOpenRecord();
  return (
    <p className="text-body leading-7 text-ink">
      {statements.map((s) => (
        <span key={s.index}>
          {s.text}{" "}
          {s.citations.map((c) => {
            const n = numbers.get(evidenceKey(c));
            const recordId = c.record_id;
            if (recordId === null) {
              return (
                <DeletedChip
                  key={evidenceKey(c)}
                  code={n ? String(n) : c.code}
                  className="mr-1 px-2 py-0 text-caption"
                />
              );
            }
            return (
              <CitationChip
                key={recordId}
                className="mr-1 px-2 py-0 align-baseline text-caption"
                aria-label={`Open quote ${n ? String(n) : c.code}`}
                onClick={() => {
                  openRecord(recordId);
                }}
              >
                {n ?? c.code}
              </CitationChip>
            );
          })}{" "}
        </span>
      ))}
    </p>
  );
}

function CountsChart({ chart }: { chart: ChatChart }) {
  const max = Math.max(1, ...chart.items.map((i) => i.record_count ?? 0));
  return (
    <figure className="space-y-2">
      <figcaption className="text-small font-medium text-ink-2">Records per item</figcaption>
      <ul className="space-y-2">
        {chart.items.map((i) => (
          <li key={i.code} className="grid grid-cols-[minmax(0,14rem)_1fr_auto] items-center gap-3">
            <span className="truncate text-small text-ink" title={i.label}>
              {i.label}
            </span>
            <span className="h-2 rounded-full bg-hairline">
              <span
                className="block h-2 rounded-full bg-lagoon"
                style={{ width: `${String(((i.record_count ?? 0) / max) * 100)}%` }}
              />
            </span>
            <span className="text-small text-ink-2 tabular-nums">
              {(i.record_count ?? 0).toLocaleString()}
            </span>
          </li>
        ))}
      </ul>
    </figure>
  );
}

function AnswerChart({ chart }: { chart: ChatChart }) {
  if (chart.kind === "counts") return <CountsChart chart={chart} />;
  const item = chart.items[0];
  if (!item || !chart.weekly) return null;
  return (
    <figure className="space-y-2">
      <figcaption className="text-small font-medium text-ink-2">
        Records per week: {item.label}
      </figcaption>
      <WeeklyChart weeks={chart.weekly} label={`Records per week for ${item.label}`} compact />
    </figure>
  );
}

function linkTarget(link: ChatLink): string {
  if (link.kind === "theme") return `/themes?theme=${link.id}`;
  if (link.kind === "request") return `/requests?group=${link.id}`;
  return `/prds/${link.id}`;
}

const linkKinds: Record<ChatLink["kind"], string> = {
  theme: "Theme",
  request: "Request",
  prd: "PRD",
};

function Links({ links }: { links: ChatLink[] }) {
  if (links.length === 0) return null;
  return (
    <nav aria-label="Related" className="flex flex-wrap gap-2">
      {links.map((link) => (
        <span key={link.code} className="inline-flex flex-wrap gap-1">
          <Link
            to={linkTarget(link)}
            className="inline-flex items-center gap-1 rounded-full border border-hairline bg-card px-3 py-1 text-small text-ink-2 hover:border-lagoon hover:text-lagoon"
          >
            <span className="text-ink-3">{linkKinds[link.kind]}</span> {link.title}
            <ChevronRight className="size-3.5" aria-hidden />
          </Link>
          {link.rank !== null && link.kind !== "prd" && (
            <Link
              to={`/priorities?item=${link.id}`}
              className="inline-flex items-center rounded-full border border-hairline bg-card px-3 py-1 text-small text-ink-2 tabular-nums hover:border-lagoon hover:text-lagoon"
            >
              Priority #{link.rank}
            </Link>
          )}
        </span>
      ))}
    </nav>
  );
}

export function Quotes({ evidence, title }: { evidence: ChatEvidence[]; title: string }) {
  const openRecord = useOpenRecord();
  if (evidence.length === 0) return null;
  return (
    <section className="space-y-3">
      <h3 className="text-small font-semibold text-ink-2">{title}</h3>
      <div className="grid gap-3 lg:grid-cols-2">
        {evidence.map((e, i) =>
          e.deleted || e.record_id === null ? (
            <DeletedQuote
              key={evidenceKey(e)}
              label={e.cited ? `Quote ${String(i + 1)}` : e.code}
            />
          ) : (
            <PullQuote
              key={e.record_id}
              compact
              clamp
              text={e.text}
              highlight={e.phrase}
              caption={
                <>
                  {e.cited && <span className="font-medium text-ink-2">Quote {i + 1} · </span>}
                  {sourceLabel(e.source_type)}
                  {e.occurred_at && <> · {formatDay(e.occurred_at)}</>}
                </>
              }
              action={
                <Button
                  variant="ghost"
                  size="sm"
                  className="-mr-2 font-medium text-lagoon"
                  onClick={() => {
                    if (e.record_id) openRecord(e.record_id);
                  }}
                >
                  Open record
                </Button>
              }
            />
          ),
        )}
      </div>
    </section>
  );
}

function argumentsText(args: Record<string, unknown>): string {
  const parts = Object.entries(args).map(([k, v]) => `${k}: ${String(v)}`);
  return parts.length > 0 ? parts.join(", ") : "no arguments";
}

/** The trace behind an answer: tools, model calls, checks and time (FR-AST-07). */
function HowBuilt({ answer }: { answer: ChatAnswer }) {
  const passed = answer.statements.length;
  return (
    <details className="group rounded-lg border border-hairline bg-card px-4 py-3 text-small text-ink-2">
      <summary className="cursor-pointer font-medium text-ink select-none">
        How this answer was built
      </summary>
      <div className="mt-3 space-y-3">
        {answer.read_as && answer.read_as.length > 0 && (
          <p>
            Read the question with{" "}
            {answer.read_as.map((r, i) => (
              <span key={r.typed}>
                {i > 0 && ", "}“{r.typed}” as “{r.read}”
              </span>
            ))}
            , the closest names in this workspace. The question is kept as you typed it.
          </p>
        )}
        {answer.tools.length > 0 ? (
          <ol className="space-y-1.5">
            {answer.tools.map((t, i) => (
              <li key={`${t.tool_name}-${String(i)}`}>
                <span className="font-medium text-ink">
                  {toolLabels[t.tool_name] ?? t.tool_name}
                </span>{" "}
                <span className="text-ink-3">({argumentsText(t.arguments)})</span>:{" "}
                {outcomeLabels[t.outcome] ?? t.outcome}
                {t.outcome === "ok" && t.records > 0 && `, ${String(t.records)} records read`},{" "}
                {String(t.duration_ms)} ms
              </li>
            ))}
          </ol>
        ) : (
          <p>No workspace data was read.</p>
        )}
        <ul className="space-y-1">
          {answer.model_calls.map((c, i) => (
            <li key={`${c.call_id}-${String(i)}`}>
              {callLabels[c.call_id] ?? c.call_id} ({c.call_id}, {c.model ?? answer.model}):{" "}
              {c.outcome === "ok" ? "done" : c.outcome.replace("_", " ")}
              {c.ms !== null && `, ${seconds(c.ms)}`}
              {typeof c.prompt_tokens === "number" &&
                `, ${num.format(c.prompt_tokens)} tokens in${
                  typeof c.output_tokens === "number" ? `, ${num.format(c.output_tokens)} out` : ""
                }`}
            </li>
          ))}
        </ul>
        <p>
          {passed} statement{passed === 1 ? "" : "s"} passed the checks (each cites records this
          answer read, quotes them exactly, and uses only computed figures)
          {answer.removed > 0 && `; ${String(answer.removed)} removed because they failed them`}.
          Total time {seconds(answer.timings.total_ms)}.
          {answer.tokens && ` Model tokens: ${tokensText(answer.tokens)}.`}
        </p>
      </div>
    </details>
  );
}

function Feedback({
  value,
  onChange,
  busy,
}: {
  value: "helpful" | "incorrect" | null;
  onChange: (value: "helpful" | "incorrect") => void;
  busy: boolean;
}) {
  return (
    <div className="flex items-center gap-1" role="group" aria-label="Was this answer right?">
      <Button
        variant="ghost"
        size="sm"
        aria-pressed={value === "helpful"}
        disabled={busy}
        className={cn(value === "helpful" && "text-lagoon")}
        onClick={() => {
          onChange("helpful");
        }}
      >
        <ThumbsUp className="size-4" aria-hidden /> Helpful
      </Button>
      <Button
        variant="ghost"
        size="sm"
        aria-pressed={value === "incorrect"}
        disabled={busy}
        className={cn(value === "incorrect" && "text-ember")}
        onClick={() => {
          onChange("incorrect");
        }}
      >
        <ThumbsDown className="size-4" aria-hidden /> Incorrect
      </Button>
    </div>
  );
}

/** One stored answer, in the Evidence Room style: claims with citations, then the quotes. */
export function AnswerCard({
  answer,
  feedback,
  onFeedback,
  feedbackBusy = false,
}: {
  answer: ChatAnswer;
  feedback: "helpful" | "incorrect" | null;
  onFeedback?: (value: "helpful" | "incorrect") => void;
  feedbackBusy?: boolean;
}) {
  const cited = answer.evidence.filter((e) => e.cited);
  const numbers = quoteNumbers(cited);
  return (
    <article className="space-y-5 rounded-xl border bg-card p-5 sm:p-6">
      {answer.kind === "answer" && <Statements statements={answer.statements} numbers={numbers} />}
      {answer.kind === "insufficient" && (
        <div className="space-y-1">
          <p className="text-body font-medium text-ink">{answer.text}</p>
          <p className="text-small text-ink-3">
            {answer.evidence.length > 0
              ? "These are the closest records found. None of them answers the question."
              : "No records in this workspace matched the question."}
          </p>
        </div>
      )}
      {answer.kind === "out_of_scope" && <p className="text-body text-ink-2">{answer.text}</p>}
      {answer.kind === "error" && (
        <p className="text-body text-ember" role="alert">
          {answer.text}
        </p>
      )}
      {(!answer.complete || answer.removed > 0) && (
        <div className="flex flex-wrap gap-2">
          {!answer.complete && <Badge variant="warning">Incomplete: time limit reached</Badge>}
          {answer.removed > 0 && (
            <Badge variant="outline">
              {answer.removed} statement{answer.removed === 1 ? "" : "s"} removed: failed the checks
            </Badge>
          )}
        </div>
      )}
      {answer.chart && <AnswerChart chart={answer.chart} />}
      <Quotes
        evidence={answer.kind === "answer" ? cited : answer.evidence}
        title={answer.kind === "answer" ? "Evidence" : "Closest records found"}
      />
      <Links links={answer.links} />
      {answer.kind !== "out_of_scope" && (
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 flex-1 basis-64">
            <HowBuilt answer={answer} />
          </div>
          {onFeedback && answer.kind !== "error" && (
            <Feedback value={feedback} onChange={onFeedback} busy={feedbackBusy} />
          )}
        </div>
      )}
    </article>
  );
}
