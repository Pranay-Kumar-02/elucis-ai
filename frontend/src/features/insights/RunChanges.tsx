import { ArrowDownRight, ArrowUpRight, Minus, Plus } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link } from "react-router";

import { PainBadge } from "@/components/evidence/Chips";
import { Panel, PanelHeader } from "@/components/layout/Panel";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { formatWhen } from "@/features/imports/labels";
import { percent } from "@/features/insights/format";
import { useRunChanges } from "@/features/insights/queries";
import type { ChangeOut, ChangeStatus } from "@/lib/api/types";
import { cn } from "@/lib/utils";

const SHOWN = 6;

const statusLabel: Record<ChangeStatus, { label: string; icon: ReactNode }> = {
  new: { label: "New", icon: <Plus aria-hidden /> },
  growing: { label: "Growing", icon: <ArrowUpRight aria-hidden /> },
  shrinking: { label: "Shrinking", icon: <ArrowDownRight aria-hidden /> },
  gone: { label: "Gone", icon: <Minus aria-hidden /> },
  steady: { label: "Steady", icon: null },
};

function StatusChip({ status }: { status: ChangeStatus }) {
  const { label, icon } = statusLabel[status];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-caption font-medium whitespace-nowrap [&>svg]:size-3",
        status === "gone" ? "border-dashed border-input text-ink-3" : "border-hairline text-ink-2",
      )}
    >
      {icon}
      {label}
    </span>
  );
}

function itemLink(c: ChangeOut): string | null {
  if (!c.id) return null; // gone: the group belongs to the older run only
  return c.kind === "theme" ? `/themes?theme=${c.id}` : `/requests?group=${c.id}`;
}

function ChangeRow({ c }: { c: ChangeOut }) {
  const to = itemLink(c);
  const name = c.name ?? c.previous_name ?? "Unnamed";
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1 px-6 py-3">
      <StatusChip status={c.status} />
      <span className="min-w-0 flex-1 basis-48">
        {to ? (
          <Link
            to={to}
            className="font-medium text-ink underline-offset-4 hover:text-accent-text hover:underline"
          >
            {name}
          </Link>
        ) : (
          <span className="font-medium text-ink-2">{name}</span>
        )}
        <span className="ml-2 text-caption text-ink-3">
          {c.kind === "theme" ? "Theme" : "Request group"}
        </span>
      </span>
      {c.pain_point && <PainBadge />}
      <span className="text-small text-ink-3 tabular-nums">
        {c.previous_records.toLocaleString()} → {c.records.toLocaleString()} records
        <span className="sr-only">
          , share {percent(c.previous_share)} to {percent(c.share)}
        </span>
        <span aria-hidden>
          {" "}
          · {percent(c.previous_share)} → {percent(c.share)}
        </span>
      </span>
    </li>
  );
}

/**
 * What changed since the previous analysis (IMP-87): new, growing, shrinking and gone themes
 * and request groups. Only changes larger than run-to-run variation are listed; the rest are
 * counted, so nothing is hidden without saying so.
 */
export function RunChanges({ ws, runId }: { ws: string; runId: string }) {
  const changes = useRunChanges(ws, runId);
  const [all, setAll] = useState(false);
  const data = changes.data;
  const items = data ? [...data.themes, ...data.requests] : [];
  const shown = items.filter((c) => c.significant);
  const small = items.filter((c) => !c.significant && c.status !== "steady").length;
  const steady = items.filter((c) => c.status === "steady").length;
  const visible = all ? shown : shown.slice(0, SHOWN);

  return (
    <Panel aria-labelledby="changes-heading">
      <PanelHeader
        id="changes-heading"
        title="Since the last analysis"
        description={
          data?.previous?.finished_at
            ? `Compared with the analysis of ${formatWhen(data.previous.finished_at)}.`
            : undefined
        }
      />
      {changes.isPending && (
        <div className="space-y-2 px-6 py-5" aria-label="Loading changes">
          <Skeleton className="h-5 w-3/4" />
          <Skeleton className="h-5 w-2/3" />
        </div>
      )}
      {changes.isError && (
        <div role="alert" className="flex flex-wrap items-center gap-3 px-6 py-5 text-small">
          <span className="text-ink-2">The comparison with the last analysis didn’t load.</span>
          <Button size="sm" variant="outline" onClick={() => void changes.refetch()}>
            Try again
          </Button>
        </div>
      )}
      {data && !data.previous && (
        <p className="px-6 py-5 text-small text-ink-3">
          This is the first analysis. After the next one, new, growing and shrinking themes and
          requests show here.
        </p>
      )}
      {data?.previous && shown.length === 0 && (
        <p className="px-6 py-5 text-small text-ink-3">
          No theme or request group changed by more than the usual run-to-run variation.
        </p>
      )}
      {visible.length > 0 && (
        <ul className="divide-y" aria-label="Changes">
          {visible.map((c) => (
            <ChangeRow key={`${c.kind}-${c.id ?? ""}-${c.previous_id ?? ""}`} c={c} />
          ))}
        </ul>
      )}
      {data?.previous && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t px-6 py-3 text-small text-ink-3">
          <span>
            {steady.toLocaleString()} unchanged
            {small > 0 &&
              ` · ${small.toLocaleString()} smaller ${small === 1 ? "change" : "changes"} within run-to-run variation`}
          </span>
          {shown.length > SHOWN && (
            <Button
              size="sm"
              variant="ghost"
              className="ml-auto"
              onClick={() => {
                setAll(!all);
              }}
            >
              {all ? "Show fewer" : `Show all ${shown.length.toLocaleString()}`}
            </Button>
          )}
        </div>
      )}
    </Panel>
  );
}
