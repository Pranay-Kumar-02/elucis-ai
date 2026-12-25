import { ArrowUpRight } from "lucide-react";
import type { ComponentProps, ReactNode } from "react";

import { cn } from "@/lib/utils";

const pill =
  "inline-flex items-center gap-1 rounded-full px-3 py-1 text-small whitespace-nowrap tabular-nums";

/** A citation inside a sentence: a small gold chip that opens the record it stands on. */
export function CitationChip({ className, children, ...props }: ComponentProps<"button">) {
  return (
    <button
      type="button"
      className={cn(
        "mx-0.5 inline-flex min-w-6 items-center justify-center rounded-md bg-accent px-1.5 align-baseline text-caption font-semibold whitespace-nowrap text-on-accent tabular-nums transition-colors hover:bg-accent-hover print:text-ink",
        className,
      )}
      {...props}
    >
      {children}
    </button>
  );
}

/** A counted figure: a gold pill that opens the evidence behind it. */
export function EvidenceChip({ className, children, ...props }: ComponentProps<"button">) {
  return (
    <button
      type="button"
      className={cn(
        pill,
        "bg-accent-soft font-medium text-accent-text transition-colors hover:bg-accent hover:text-on-accent",
        className,
      )}
      {...props}
    >
      {children}
      <ArrowUpRight className="size-3.5" aria-hidden />
    </button>
  );
}

/** A citation whose record was permanently deleted (IMP-89): kept as a marker, opens nothing. */
export function DeletedChip({ code, className }: { code: string; className?: string }) {
  return (
    <span
      className={cn(pill, "border border-dashed border-hairline text-ink-3", className)}
      title="This record was permanently deleted; its text is no longer kept."
    >
      {code} · Record deleted
    </span>
  );
}

/** A plain fact pill (share, customers). */
export function FactChip({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <span className={cn(pill, "border border-hairline bg-card text-ink-2", className)}>
      {children}
    </span>
  );
}

/** Data the source did not contain, said plainly instead of shown as zero. */
export function MissingDataChip({ children }: { children: ReactNode }) {
  return (
    <span className={cn(pill, "border border-dashed border-input text-ink-3")}>{children}</span>
  );
}

export function PainBadge({
  className,
  children = "Pain point",
}: {
  className?: string;
  children?: ReactNode;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full bg-accent-soft px-2.5 py-0.5 text-caption font-semibold whitespace-nowrap text-accent-text",
        className,
      )}
    >
      {children}
    </span>
  );
}

/** A thin share bar. Grows in once on first render. */
export function ShareBar({
  share,
  max,
  className,
}: {
  share: number;
  max: number;
  className?: string;
}) {
  const width = max > 0 ? Math.max(2, (share / max) * 100) : 0;
  return (
    <span aria-hidden className={cn("block h-1 overflow-hidden rounded-full bg-hover", className)}>
      <span
        className="block h-full animate-bar-grow rounded-full bg-accent"
        style={{ width: `${String(width)}%` }}
      />
    </span>
  );
}
