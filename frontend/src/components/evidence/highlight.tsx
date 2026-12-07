import type { ReactNode } from "react";

/** A phrase this large a share of the quote points at nothing in particular. */
const MAX_HIGHLIGHT_SHARE = 0.8;

/**
 * Splits text around the first case-insensitive occurrence of `phrase` and marks it. The
 * phrase must come from the data (a cited span); when it is absent or not found, the text
 * is returned unmarked: a highlight is never invented. A phrase covering the whole quote or
 * at least 80% of its characters is not marked either.
 */
export function withHighlight(text: string, phrase?: string | null): ReactNode {
  if (!phrase || !canHighlight(text, phrase)) return text;
  const at = text.toLowerCase().indexOf(phrase.toLowerCase());
  return (
    <>
      {text.slice(0, at)}
      <mark>{text.slice(at, at + phrase.length)}</mark>
      {text.slice(at + phrase.length)}
    </>
  );
}

/** Whether `withHighlight` would mark `phrase` in `text`, so a caption can say so honestly. */
export function canHighlight(text: string, phrase?: string | null): boolean {
  if (!phrase) return false;
  const at = text.toLowerCase().indexOf(phrase.toLowerCase());
  return at >= 0 && phrase.length < MAX_HIGHLIGHT_SHARE * text.length;
}
