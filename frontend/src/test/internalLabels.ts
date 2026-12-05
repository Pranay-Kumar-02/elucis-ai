/**
 * Patterns for internal project labels that must never reach the UI (product standard in
 * CLAUDE.md). They are generic on purpose, so this file does not itself contain the labels.
 * No word boundaries: a page's textContent joins adjacent elements ("Elucis AIGroup 4").
 */
export const INTERNAL_LABELS: readonly RegExp[] = [
  /Group\s*\d+/i, // team group numbers
  /[A-Z]-\d+-\d+/, // project codes such as X-1-2
  /Batch/, // cohort labels
  /internship/i,
  /development build/i,
  /Milestone/,
];

/** The first internal label found in the text, or null. */
export function findInternalLabel(
  text: string,
  patterns: readonly RegExp[] = INTERNAL_LABELS,
): string | null {
  for (const pattern of patterns) {
    const match = pattern.exec(text);
    if (match) return match[0];
  }
  return null;
}
