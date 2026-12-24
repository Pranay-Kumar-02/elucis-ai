import type { ReactNode } from "react";

import { withHighlight } from "@/components/evidence/highlight";
import { cn } from "@/lib/utils";

/**
 * Customer words typeset as evidence: quote paper and Plex Serif, with the cited
 * phrase underlined in pink. `caption` says where the words come from; `action` is usually the button that opens the record.
 */
export function PullQuote({
  text,
  highlight,
  caption,
  action,
  compact = false,
  clamp = false,
  bare = false,
  className,
}: {
  text: string;
  highlight?: string | null;
  caption: ReactNode;
  action?: ReactNode;
  compact?: boolean;
  /** Cut long quotes to four lines where the quote is a preview, not the evidence itself. */
  clamp?: boolean;
  /** No paper of its own, where the quote fills one half of a larger card. */
  bare?: boolean;
  className?: string;
}) {
  return (
    <figure
      className={cn(
        !bare && "rounded-xl border border-quote-border bg-quote-paper",
        !bare && (compact ? "p-4" : "p-5 sm:p-6"),
        className,
      )}
    >
      <blockquote
        className={cn(
          "min-w-0 font-serif break-words text-quote-ink",
          compact ? "text-voice-sm" : "text-voice",
          clamp && "line-clamp-4",
        )}
      >
        {withHighlight(text, highlight)}
      </blockquote>
      <figcaption
        className={cn(
          "flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-small text-ink-2",
          compact ? "mt-2.5" : "mt-4",
        )}
      >
        <span>{caption}</span>
        {action}
      </figcaption>
    </figure>
  );
}
