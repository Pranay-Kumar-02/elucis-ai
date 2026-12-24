import { CalendarOff, Minus, TrendingDown, TrendingUp } from "lucide-react";
import { useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

import {
  EvidenceChip,
  FactChip,
  MissingDataChip,
  PainBadge,
  ShareBar,
} from "@/components/evidence/Chips";
import { PullQuote } from "@/components/evidence/PullQuote";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Skeleton } from "@/components/ui/skeleton";
import { GeneratePrdButton } from "@/features/documents/GeneratePrdButton";
import { formatDay } from "@/features/imports/labels";
import { percent } from "@/features/insights/format";
import { reach } from "@/features/insights/rank";
import { useOpenRecord } from "@/features/insights/openRecord";
import { useThemeDetail } from "@/features/insights/queries";
import { WeeklyChart } from "@/features/insights/WeeklyChart";
import type { EvidenceOut, InsightsFilters, ThemeOut, Trend } from "@/lib/api/types";
import { cn } from "@/lib/utils";

const trendMeta: Record<Trend, { icon: typeof Minus; label: string }> = {
  up: { icon: TrendingUp, label: "Rising" },
  down: { icon: TrendingDown, label: "Falling" },
  flat: { icon: Minus, label: "Steady" },
  undated: { icon: CalendarOff, label: "No dates" },
};

export function TrendLabel({ trend, attention = false }: { trend: Trend; attention?: boolean }) {
  const meta = trendMeta[trend];
  const Icon = meta.icon;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 text-small whitespace-nowrap",
        attention && trend === "up" ? "font-medium text-ember" : "text-ink-3",
      )}
    >
      <Icon className="size-3.5" aria-hidden />
      {meta.label}
    </span>
  );
}

/** One source type in the singular, for a quote's caption. */
const sourceNoun: Record<string, string> = {
  review: "Customer review",
  ticket: "Support ticket",
  feature_request: "Feature request",
  transcript: "Meeting transcript",
  other: "Customer feedback",
};

/** A customer's words with where they came from, and the button that opens the record. */
export function EvidenceQuote({
  item,
  compact = false,
  clamp = false,
  bare = false,
}: {
  item: EvidenceOut;
  compact?: boolean;
  clamp?: boolean;
  bare?: boolean;
}) {
  const openRecord = useOpenRecord();
  const ref = `E-${item.record_id.slice(0, 6)}`;
  return (
    <PullQuote
      compact={compact}
      clamp={clamp}
      bare={bare}
      text={item.text}
      highlight={item.phrase ?? null}
      caption={
        <>
          {sourceNoun[item.source_type] ?? "Customer feedback"}
          {item.occurred_at && <> · {formatDay(item.occurred_at)}</>}
          {item.rating !== null && <> · {item.rating} of 5 stars</>} · personal data masked
          {item.cited && (
            <span className="ml-2 font-medium whitespace-nowrap text-ink">
              Cited in the theme name
            </span>
          )}
        </>
      }
      action={
        <button
          type="button"
          aria-label={`Open record ${ref}`}
          className="rounded font-medium text-lagoon underline-offset-4 hover:underline"
          onClick={() => {
            openRecord(item.record_id);
          }}
        >
          Open record {ref}
        </button>
      }
    />
  );
}

function RankedRow({
  theme,
  rank,
  identities,
  maxShare,
  selected,
  tabId,
  panelId,
  onSelect,
  onKeyDown,
  buttonRef,
}: {
  theme: ThemeOut;
  rank: number;
  identities: boolean;
  maxShare: number;
  selected: boolean;
  tabId: string;
  panelId: string;
  onSelect: () => void;
  onKeyDown: (e: KeyboardEvent<HTMLButtonElement>) => void;
  buttonRef: (el: HTMLButtonElement | null) => void;
}) {
  const count = reach(theme, identities);
  return (
    <button
      ref={buttonRef}
      type="button"
      role="tab"
      id={tabId}
      aria-selected={selected}
      aria-controls={panelId}
      tabIndex={selected ? 0 : -1}
      onClick={onSelect}
      onKeyDown={onKeyDown}
      className={cn(
        "grid w-full grid-cols-[1.5rem_minmax(0,1fr)_auto] items-start gap-x-2 rounded-xl border px-4 py-3.5 text-left transition-colors duration-150",
        selected
          ? "border-hairline-strong bg-lagoon-tint"
          : "border-hairline bg-transparent hover:border-hairline-strong hover:bg-card",
      )}
    >
      <span className={cn("text-body font-semibold", selected ? "text-ember" : "text-ink-3")}>
        {rank}
      </span>
      <span className="min-w-0 space-y-2.5">
        <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="text-body font-semibold text-ink">{theme.name}</span>
          {theme.pain_point && <PainBadge />}
        </span>
        <ShareBar share={theme.share} max={maxShare} pain={selected} />
      </span>
      <span className="text-right leading-tight">
        <span className="block text-body font-semibold text-ink">{count.toLocaleString()}</span>
        <span className="text-small text-ink-2">{percent(theme.share)}</span>
      </span>
    </button>
  );
}

function Card({
  title,
  aside,
  children,
}: {
  title: string;
  aside?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="rounded-xl border p-5">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-heading font-semibold">{title}</h3>
        {aside}
      </div>
      {children}
    </section>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="space-y-1 rounded-xl bg-surface-2 p-4">
      <dt className="text-small text-ink-2">{label}</dt>
      <dd className="text-title font-semibold tracking-[-0.02em]">{value}</dd>
    </div>
  );
}

/** 1 for the theme with the most records; equal counts share a place. */
const placeByRecords = (list: ThemeOut[], theme: ThemeOut) =>
  1 + list.filter((t) => t.record_count > theme.record_count).length;

const FOUND_STEPS = [
  {
    title: "Grouped by meaning",
    text: "Each record was turned into a meaning vector, and records that say the same thing were clustered together.",
  },
  {
    title: "Named from cited records",
    text: "A language model named the theme from a sample of its records and cited the ones it used.",
  },
  {
    title: "Citations checked",
    text: "The name was kept only after every citation was checked against the theme's own records.",
  },
];

function ThemeDossier({
  theme,
  rank,
  total,
  painRank,
  recordRank,
  identities,
  ws,
  filters,
  id,
  labelledBy,
  extra,
}: {
  theme: ThemeOut;
  rank: number;
  total: number;
  /** Its place among the pain points of the list, when it is one. */
  painRank: { rank: number; of: number } | null;
  /** Its place by records in the list, however the list is sorted. */
  recordRank: number;
  identities: boolean;
  ws: string;
  filters: InsightsFilters;
  id: string;
  labelledBy: string;
  extra?: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const detail = useThemeDetail(ws, theme.id, filters, open);
  const evidenceId = useId();
  const quotes = [...theme.evidence].sort((a, b) => Number(b.cited) - Number(a.cited)).slice(0, 2);
  const shown = new Set(quotes.map((q) => q.record_id));
  const more = detail.data?.evidence.filter((e) => !shown.has(e.record_id)) ?? [];
  const negative = theme.sentiment["negative"] ?? 0;
  const dated = theme.weekly.some((w) => w.n > 0);
  return (
    <section
      role="tabpanel"
      id={id}
      aria-labelledby={labelledBy}
      className="space-y-6 rounded-2xl border bg-card p-5 md:p-8"
    >
      <header className="space-y-3">
        <p className="flex flex-wrap items-center gap-2 text-small text-ink-3">
          <span className="tabular-nums">
            Theme {rank} of {total}
          </span>
          {theme.pain_point && <PainBadge />}
          {theme.vocal_flag && <FactChip>Mostly one customer</FactChip>}
        </p>
        <h2 className="text-title leading-[1.15] font-semibold tracking-[-0.025em] text-balance text-ink sm:text-[2rem]">
          {theme.name}
        </h2>
        {theme.description && (
          <p className="max-w-prose text-body text-ink-2">{theme.description}</p>
        )}
        {theme.pain_point && <GeneratePrdButton kind="theme" id={theme.id} />}
        <div className="flex flex-wrap gap-2 pt-1">
          <EvidenceChip
            aria-expanded={open}
            aria-controls={evidenceId}
            onClick={() => {
              setOpen((v) => !v);
            }}
          >
            {theme.record_count.toLocaleString()} record{theme.record_count === 1 ? "" : "s"}
          </EvidenceChip>
          {identities ? (
            <FactChip>
              {theme.known_customers.toLocaleString()} customer
              {theme.known_customers === 1 ? "" : "s"}
              {theme.unknown_identity_records > 0 && (
                <span className="text-ink-3">
                  ·{" "}
                  {theme.identity_coverage === 0
                    ? "no customer IDs"
                    : `${percent(theme.identity_coverage)} identified`}
                </span>
              )}
            </FactChip>
          ) : (
            <MissingDataChip>Customer IDs not in this source</MissingDataChip>
          )}
          {negative > 0 && <FactChip>{percent(negative / theme.record_count)} negative</FactChip>}
          {!dated && <MissingDataChip>Dates not in this source</MissingDataChip>}
        </div>
      </header>

      <dl className="grid grid-cols-[repeat(auto-fit,minmax(8.5rem,1fr))] gap-3">
        <Metric label="Records" value={theme.record_count.toLocaleString()} />
        <Metric label="Share of feedback" value={percent(theme.share)} />
        {painRank ? (
          <Metric
            label={
              painRank.of === 1
                ? "The only pain point"
                : `Rank among ${String(painRank.of)} pain points`
            }
            value={`#${String(painRank.rank)}`}
          />
        ) : (
          <Metric label={`Rank among ${String(total)} themes`} value={`#${String(recordRank)}`} />
        )}
      </dl>

      {quotes.length > 0 ? (
        <div className="space-y-3">
          {quotes.map((q) => (
            <EvidenceQuote key={q.record_id} item={q} />
          ))}
        </div>
      ) : (
        <p className="text-small text-ink-3">No quotes in this period.</p>
      )}

      {open && (
        <section id={evidenceId} aria-label="All evidence" className="space-y-3">
          <h3 className="text-heading font-semibold">More evidence</h3>
          {detail.isPending && <Skeleton className="h-24 w-full" />}
          {detail.isError && (
            <ErrorAlert
              error={detail.error}
              title="More evidence could not load"
              onRetry={() => void detail.refetch()}
            />
          )}
          {detail.data &&
            (more.length > 0 ? (
              more.map((e) => <EvidenceQuote key={e.record_id} item={e} compact />)
            ) : (
              <p className="text-small text-ink-3">The quotes above are all there is.</p>
            ))}
        </section>
      )}

      <div className="space-y-4">
        <Card
          title="Over time"
          aside={
            dated ? <TrendLabel trend={theme.trend} attention={theme.pain_point} /> : undefined
          }
        >
          {dated ? (
            <>
              <WeeklyChart
                weeks={theme.weekly}
                label={`Weekly records for ${theme.name}`}
                tone={theme.pain_point ? "pain" : "default"}
              />
              {theme.undated > 0 && (
                <p className="mt-2 text-small text-ink-3">
                  {theme.undated.toLocaleString()} records have no date.
                </p>
              )}
            </>
          ) : (
            <p className="text-small text-ink-3">
              These records carry no dates, so there is no trend to draw.
            </p>
          )}
        </Card>
        <Card title="How this theme was found">
          <ol className="grid gap-4 sm:grid-cols-3">
            {FOUND_STEPS.map((step, i) => (
              <li key={step.title} className="space-y-1">
                <p className="flex items-center gap-2 text-small font-semibold text-ink">
                  <span className="flex size-5 items-center justify-center rounded-full bg-lagoon-tint text-caption text-lagoon">
                    {i + 1}
                  </span>
                  {step.title}
                </p>
                <p className="text-small text-ink-3">{step.text}</p>
              </li>
            ))}
          </ol>
        </Card>
        {extra}
      </div>
    </section>
  );
}

/**
 * Master-detail for themes: the ranked list on the left (a vertical tab list: arrow keys,
 * Home and End move the selection) and the selected theme's dossier on the right.
 */
export function ThemeExplorer({
  themes,
  identities,
  ws,
  filters,
  heading,
  aside,
  defaultId,
  rankedBy,
  extra,
}: {
  themes: ThemeOut[];
  identities: boolean;
  ws: string;
  filters: InsightsFilters;
  heading: string;
  aside?: ReactNode;
  /** The theme opened first (the headline's subject); the top one when absent. */
  defaultId?: string | undefined;
  /** What the list is ordered by, when not by reach (the Themes page sorts). */
  rankedBy?: string;
  /** More sections at the end of the selected theme's dossier. */
  extra?: (theme: ThemeOut) => ReactNode;
}) {
  const [chosen, setChosen] = useState<string | null>(null);
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);
  const base = useId();
  // A filter can remove the chosen theme; the top one is shown then.
  const index = Math.max(
    0,
    themes.findIndex((t) => t.id === (chosen ?? defaultId)),
  );
  const selected = themes[index];
  const pains = themes.filter((t) => t.pain_point);
  const maxShare = Math.max(0, ...themes.map((t) => t.share));
  const panelId = `${base}-dossier`;
  const tabId = (i: number) => `${base}-tab-${String(i)}`;

  const onKeyDown = (e: KeyboardEvent<HTMLButtonElement>, i: number) => {
    const n = themes.length;
    const next =
      e.key === "ArrowDown"
        ? (i + 1) % n
        : e.key === "ArrowUp"
          ? (i - 1 + n) % n
          : e.key === "Home"
            ? 0
            : e.key === "End"
              ? n - 1
              : -1;
    const theme = themes[next];
    if (!theme) return;
    e.preventDefault();
    setChosen(theme.id);
    buttons.current[next]?.focus();
  };

  return (
    <section aria-labelledby={`${base}-heading`} className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id={`${base}-heading`} className="text-section font-semibold">
          {heading}
        </h2>
        {aside && <p className="text-small text-ink-3">{aside}</p>}
      </div>
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <div className="lg:sticky lg:top-20">
          <div className="flex justify-between px-1 pb-2 text-small text-ink-3">
            <span>Ranked by {rankedBy ?? (identities ? "customers" : "records")}</span>
            <span>{identities ? "Customers" : "Records"}</span>
          </div>
          <div
            role="tablist"
            aria-orientation="vertical"
            aria-label={heading}
            className="space-y-2"
          >
            {themes.map((t, i) => (
              <RankedRow
                key={t.id}
                theme={t}
                rank={i + 1}
                identities={identities}
                maxShare={maxShare}
                selected={i === index}
                tabId={tabId(i)}
                panelId={panelId}
                onSelect={() => {
                  setChosen(t.id);
                }}
                onKeyDown={(e) => {
                  onKeyDown(e, i);
                }}
                buttonRef={(el) => {
                  buttons.current[i] = el;
                }}
              />
            ))}
          </div>
        </div>
        {selected && (
          <ThemeDossier
            key={selected.id}
            theme={selected}
            rank={index + 1}
            total={themes.length}
            recordRank={placeByRecords(themes, selected)}
            painRank={
              selected.pain_point
                ? { rank: placeByRecords(pains, selected), of: pains.length }
                : null
            }
            identities={identities}
            ws={ws}
            filters={filters}
            id={panelId}
            labelledBy={tabId(index)}
            extra={extra?.(selected)}
          />
        )}
      </div>
    </section>
  );
}
