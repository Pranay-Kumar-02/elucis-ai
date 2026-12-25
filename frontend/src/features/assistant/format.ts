import type { ChatAnswer, ChatEvidence, RequestOut, ThemeOut } from "@/lib/api/types";

/** The key a citation and its evidence share; a deleted record has only its code (IMP-89). */
export function evidenceKey(e: { code: string; record_id: string | null }): string {
  return e.record_id ?? `deleted:${e.code}`;
}

/** Each cited record gets a number, in the order the answer first cites it. */
export function quoteNumbers(evidence: ChatEvidence[]): Map<string, number> {
  return new Map(evidence.map((e, i) => [evidenceKey(e), i + 1]));
}

/** The question with its misspelt words as they were read, or null when none was corrected. */
export function readQuestion(question: string, readAs: ChatAnswer["read_as"]): string | null {
  const read = (readAs ?? []).reduce((text, { typed, read: word }) => {
    const at = text.toLowerCase().indexOf(typed.toLowerCase());
    return at < 0 ? text : text.slice(0, at) + word + text.slice(at + typed.length);
  }, question);
  return read === question ? null : read;
}

/** Starter questions from the workspace's real top themes and request groups. */
export function starterQuestions(themes: ThemeOut[], requests: RequestOut[]): string[] {
  const byRecords = [...themes].sort((a, b) => b.record_count - a.record_count);
  const pain = byRecords.find((t) => t.pain_point);
  const out: string[] = [];
  if (pain) out.push(`Why are customers unhappy about “${pain.name}”?`);
  const top = byRecords.find((t) => t !== pain);
  if (top) out.push(`What are customers saying about “${top.name}”?`);
  if (requests.length > 0) out.push("What do customers want most?");
  const [first, second] = byRecords;
  if (first && second) out.push(`Compare “${first.name}” and “${second.name}”.`);
  return out.slice(0, 4);
}

export const RECENT = 8;

/** The most recent conversations (the list comes newest first), keeping the open one. */
export function recentFirst<T extends { id: string }>(
  items: T[],
  current: string | null,
  all: boolean,
): T[] {
  if (all || items.length <= RECENT) return items;
  const recent = items.slice(0, RECENT);
  const open = items.find((s) => s.id === current);
  return open && !recent.includes(open) ? [...recent, open] : recent;
}
