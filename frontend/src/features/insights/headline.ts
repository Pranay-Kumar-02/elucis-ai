import { percent } from "@/features/insights/format";
import type { InsightsOut, ThemeOut } from "@/lib/api/types";

export interface Headline {
  /** The theme the sentence is about, or null when there is no theme to name. */
  subject: ThemeOut | null;
  /** Words after the subject's name, completing the first sentence. */
  claim: string;
  /** The supporting sentence, with the figures. */
  detail: string;
}

const plural = (n: number, one: string, many = `${one}s`) =>
  `${n.toLocaleString()} ${n === 1 ? one : many}`;

/**
 * The Insights headline, built from the figures with fixed wording (no model involved).
 * `ranked` is the theme list in display order; the first pain point in it leads.
 */
export function buildHeadline(data: InsightsOut, ranked: ThemeOut[]): Headline {
  const pain = ranked.find((t) => t.pain_point);
  const subject = pain ?? ranked[0] ?? null;
  if (!subject) {
    return {
      subject: null,
      claim: "",
      detail:
        data.records_analysed === 0
          ? "Nothing to show for these filters."
          : `${plural(data.records_analysed, "record")} analysed; none share a theme yet.`,
    };
  }
  const raise = `${plural(subject.record_count, "record")} ${subject.record_count === 1 ? "raises" : "raise"} it, ${percent(subject.share)} of everything analysed.`;
  if (pain) {
    const more = Math.max(0, data.pain_points - 1);
    return {
      subject,
      claim: " is the loudest pain point in your feedback.",
      detail:
        more > 0
          ? `${raise} ${plural(more, "more pain point")} ${more === 1 ? "follows" : "follow"}.`
          : `${raise} It is the only pain point.`,
    };
  }
  return {
    subject,
    claim: " is the theme raised most in your feedback.",
    detail: `${raise} No theme is mostly problems or negative feedback, so there are no pain points.`,
  };
}
