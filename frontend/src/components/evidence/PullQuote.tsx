import type { ReactNode } from "react";

import { withHighlight } from "@/components/evidence/highlight";
import { cn } from "@/lib/utils";

/** The marigold opening quote mark, drawn rather than typed so it sits on the paper. */
export function QuoteMark({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 32 24"
      aria-hidden
      className={cn("h-5 w-7 shrink-0 text-marigold", className)}
    >
      <path
        fill="currentColor"
        d="M0 24V14.2C0 6.6 4 1.9 11.4 0l1.5 3.6C8.8 5 6.9 7.7 6.6 11.2H12V24H0Zm19.1 0V14.2C19.1 6.6 23.1 1.9 30.5 0L32 3.6c-4.1 1.4-6 4.1-6.3 7.6h5.4V24H19.1Z"
      />
    </svg>
  );
}

/**
 * Customer words typeset as evidence: quote paper, a marigold mark, Plex Serif. `caption`
 * says where the words come from; `action` is usually the button that opens the record.
 */
export function PullQuote({
  text,
  highlight,
  caption,
  action,
  compact = false,
  clamp = false,
  className,
}: {
  text: string;
  highlight?: string | null;
  caption: ReactNode;
  action?: ReactNode;
  compact?: boolean;
  /** Cut long quotes to four lines where the quote is a preview, not the evidence itself. */
  clamp?: boolean;
  className?: string;
}) {
  return (
    <figure
      className={cn(
        "rounded-xl border border-quote-border bg-quote-paper",
        compact ? "px-4 py-3.5" : "px-4 py-4 sm:px-6 sm:py-5",
        className,
      )}
    >
      <div className={cn("flex", compact ? "gap-3" : "gap-4")}>
        <QuoteMark className={compact ? "mt-1 h-4 w-5" : "mt-1.5"} />
        <blockquote
          className={cn(
            "min-w-0 font-serif break-words text-ink",
            compact ? "text-voice-sm" : "text-voice",
            clamp && "line-clamp-4",
          )}
        >
          {withHighlight(text, highlight)}
        </blockquote>
      </div>
      <figcaption
        className={cn(
          "flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-small text-ink-3",
          compact ? "mt-2 pl-8" : "mt-3 sm:pl-11",
        )}
      >
        <span>{caption}</span>
        {action}
      </figcaption>
    </figure>
  );
}
