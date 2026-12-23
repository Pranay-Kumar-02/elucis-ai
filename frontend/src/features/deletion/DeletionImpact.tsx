import { AlertTriangle } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";

import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { impactLines } from "@/features/deletion/impact";
import { scrollBehavior } from "@/lib/utils";
import type { DeletionImpactOut } from "@/lib/api/types";

/**
 * The confirmation step of a deletion: the impact read from the server, then one destructive
 * button. Nothing is deleted until that button is pressed.
 */
export function DeletionConfirm({
  title,
  impact,
  extra,
  error,
  pending,
  confirmLabel,
  ready = true,
  onConfirm,
  onCancel,
  children,
}: {
  title: string;
  impact: {
    data?: DeletionImpactOut | undefined;
    isPending: boolean;
    error: unknown;
    isError: boolean;
  };
  extra?: string[];
  error: unknown;
  pending: boolean;
  confirmLabel: string;
  /** False until the Owner has confirmed in the children (for example by typing a name). */
  ready?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
  children?: ReactNode;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    // It opens below the content (the drawer, the import page): bring it into view and move
    // focus to it, so keyboard and screen-reader users land on the impact.
    heading.current?.scrollIntoView({ block: "center", behavior: scrollBehavior() });
    heading.current?.focus({ preventScroll: true });
  }, []);
  return (
    <section
      aria-label={title}
      className="space-y-3 rounded-xl border border-destructive/40 bg-destructive/5 px-4 py-4"
    >
      <h3
        ref={heading}
        tabIndex={-1}
        className="flex items-center gap-2 text-small font-semibold text-ink outline-none"
      >
        <AlertTriangle className="size-4 text-destructive" aria-hidden />
        {title}
      </h3>
      {impact.isPending && (
        <div className="space-y-2" aria-label="Checking what this affects">
          <Skeleton className="h-4 w-3/4" />
          <Skeleton className="h-4 w-1/2" />
        </div>
      )}
      {impact.isError && (
        <ErrorAlert error={impact.error} title="Could not check what this affects" />
      )}
      {impact.data && (
        <ul className="list-disc space-y-1 pl-5 text-small text-ink-2">
          {impactLines(impact.data, extra).map((line) => (
            <li key={line}>{line}</li>
          ))}
          <li>
            This is permanent and cannot be undone. The audit log keeps only who deleted it and
            when, never the deleted text.
          </li>
        </ul>
      )}
      {children}
      {Boolean(error) && <ErrorAlert error={error} title="Nothing was deleted" />}
      <div className="flex flex-wrap gap-2">
        <Button
          variant="destructive"
          size="sm"
          disabled={!impact.data || !ready || pending}
          onClick={onConfirm}
        >
          {pending ? "Deleting…" : confirmLabel}
        </Button>
        <Button variant="ghost" size="sm" disabled={pending} onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </section>
  );
}
