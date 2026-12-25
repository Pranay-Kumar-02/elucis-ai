import { useState } from "react";

import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { StatusChip } from "@/features/documents/PrdsPage";
import { formatWhen } from "@/features/imports/labels";
import type { DecisionOut } from "@/lib/api/types";

/** An approval, or a send-back when there is a reason. */
export interface ApprovalInput {
  acknowledged: string[];
  reason?: string;
}

const verb = { approved: "approved", sent_back: "sent back" } as const;

/** Status, approver and date of a PRD, report or roadmap, with Approve and Send back for Editors
 * (FR-DOC-08). Flagged claims are ticked one by one before approving (SEC-13). */
export function ApprovalPanel({
  status,
  last,
  decisions,
  flags = [],
  canDecide,
  hint,
  decide,
}: {
  status: "draft" | "approved";
  last: DecisionOut | null;
  decisions: DecisionOut[];
  flags?: { id: string; text: string }[];
  canDecide: boolean;
  hint?: string | undefined;
  decide: {
    mutate: (input: ApprovalInput, options: { onSuccess: () => void }) => void;
    isPending: boolean;
    isError: boolean;
    error: Error | null;
  };
}) {
  const [open, setOpen] = useState<"approve" | "send-back" | null>(null);
  const [ticked, setTicked] = useState<ReadonlySet<string>>(new Set());
  const [reason, setReason] = useState("");
  const earlier = decisions.filter((d) => d.id !== last?.id);
  const form = canDecide ? open : null;
  const send = (input: ApprovalInput) => {
    decide.mutate(input, {
      onSuccess: () => {
        setOpen(null);
        setReason("");
      },
    });
  };
  const approve = () => {
    send({ acknowledged: flags.map((f) => f.id) });
  };
  return (
    <section aria-labelledby="approval-heading" className="space-y-3 rounded-xl border bg-card p-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
        <div className="min-w-0 flex-1 basis-64 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 id="approval-heading" className="text-body font-semibold">
              Approval
            </h2>
            <StatusChip status={status} decision={last} />
          </div>
          <p className="text-small text-ink-2" role="status">
            {last
              ? `${last.decision === "approved" ? "Approved" : "Sent back"} by ${last.by} on ${formatWhen(last.at)}.`
              : "Draft, not approved yet."}
            {last !== null &&
              last.acknowledged > 0 &&
              ` ${String(last.acknowledged)} flagged claim${last.acknowledged === 1 ? "" : "s"} acknowledged.`}
          </p>
          {last?.reason && (
            <p className="text-small break-words whitespace-pre-line text-ink">{last.reason}</p>
          )}
          {hint && <p className="text-small text-ink-3">{hint}</p>}
        </div>
        {canDecide && form === null && (
          <div className="flex flex-wrap gap-2 print:hidden">
            <Button
              size="sm"
              disabled={decide.isPending}
              onClick={() => {
                if (flags.length > 0) setOpen("approve");
                else approve();
              }}
            >
              {decide.isPending ? "Saving…" : flags.length > 0 ? "Approve…" : "Approve"}
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={decide.isPending}
              onClick={() => {
                setOpen("send-back");
              }}
            >
              Send back…
            </Button>
          </div>
        )}
      </div>
      {form && (
        <form
          className="space-y-3 border-t pt-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (form === "approve") approve();
            else send({ acknowledged: [], reason: reason.trim() });
          }}
        >
          {form === "approve" ? (
            <fieldset className="space-y-2">
              <legend className="mb-2 text-small font-medium">
                Tick each flagged claim you accept as it is
              </legend>
              {flags.map((f) => (
                <label key={f.id} className="flex items-start gap-2 text-small text-ink-2">
                  <input
                    type="checkbox"
                    className="mt-1 shrink-0"
                    checked={ticked.has(f.id)}
                    onChange={(e) => {
                      const next = new Set(ticked);
                      if (e.target.checked) next.add(f.id);
                      else next.delete(f.id);
                      setTicked(next);
                    }}
                  />
                  <span className="min-w-0 break-words">{f.text}</span>
                </label>
              ))}
            </fieldset>
          ) : (
            <div className="space-y-2">
              <Label htmlFor="send-back-reason">What has to change?</Label>
              <Textarea
                id="send-back-reason"
                className="min-h-20"
                value={reason}
                required
                maxLength={1000}
                onChange={(e) => {
                  setReason(e.target.value);
                }}
              />
            </div>
          )}
          <div className="flex flex-wrap gap-2">
            <Button
              type="submit"
              size="sm"
              disabled={
                decide.isPending ||
                (form === "approve" ? !flags.every((f) => ticked.has(f.id)) : !reason.trim())
              }
            >
              {decide.isPending ? "Saving…" : form === "approve" ? "Approve" : "Send back"}
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={decide.isPending}
              onClick={() => {
                setOpen(null);
              }}
            >
              Cancel
            </Button>
          </div>
        </form>
      )}
      {decide.isError && <ErrorAlert error={decide.error} title="Your decision was not saved" />}
      {earlier.length > 0 && (
        <details className="text-small text-ink-2">
          <summary className="w-fit cursor-pointer font-medium">
            Earlier decisions ({earlier.length})
          </summary>
          <ul className="mt-2 space-y-2">
            {earlier.map((d) => (
              <li key={d.id} className="break-words">
                {d.version === null ? "Roadmap" : `Version ${String(d.version)}`} {verb[d.decision]}{" "}
                by {d.by} on {formatWhen(d.at)}
                {d.reason && (
                  <span className="block whitespace-pre-line text-ink-3">{d.reason}</span>
                )}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
