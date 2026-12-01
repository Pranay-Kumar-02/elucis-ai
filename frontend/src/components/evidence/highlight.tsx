import type { ReactNode } from "react";

/**
 * Splits text around the first case-insensitive occurrence of `phrase` and marks it. The
 * phrase must come from the data (a cited span); when it is absent or not found, the text
 * is returned unmarked: a highlight is never invented.
 */
export function withHighlight(text: string, phrase?: string | null): ReactNode {
  const at = phrase ? text.toLowerCase().indexOf(phrase.toLowerCase()) : -1;
  if (!phrase || at < 0) return text;
  return (
    <>
      {text.slice(0, at)}
      <mark>{text.slice(at, at + phrase.length)}</mark>
      {text.slice(at + phrase.length)}
    </>
  );
}
