import type { DeletionImpactOut } from "@/lib/api/types";

const plural = (n: number, one: string, many: string) =>
  `${n.toLocaleString()} ${n === 1 ? one : many}`;

/** What a deletion changes, in the order a reader weighs it (FR-ING-12). */
export function impactLines(impact: DeletionImpactOut, extra: string[] = []): string[] {
  const lines = [plural(impact.records, "feedback record", "feedback records") + " deleted"];
  if (impact.analysed > 0)
    lines.push(
      `${plural(impact.analysed, "record leaves", "records leave")} the current analysis` +
        (impact.themes + impact.request_groups > 0
          ? `: ${plural(impact.themes, "theme", "themes")} and ${plural(
              impact.request_groups,
              "request group",
              "request groups",
            )} lose records, and their counts drop at once`
          : ""),
    );
  if (impact.files > 0)
    lines.push(
      "import_id" in impact
        ? "The uploaded file is deleted too, because it holds the original text"
        : "Its row is cut out of the uploaded file it came from, so the original text is gone; the rest of the file is kept, and the other records still trace to it",
    );
  if (impact.theme_names > 0)
    lines.push(
      `${plural(impact.theme_names, "theme name cites", "theme names cite")} ${
        impact.records === 1 ? "this record" : "these records"
      }: it reads "Theme N, renaming after deletion" until the next analysis names it again`,
    );
  if (impact.group_names > 0)
    lines.push(
      `${plural(impact.group_names, "request group is", "request groups are")} titled with ${
        impact.records === 1 ? "this record's" : "these records'"
      } words: the title changes to the ask its other records share`,
    );
  if (impact.human_labels > 0)
    lines.push(`${plural(impact.human_labels, "reviewed label", "reviewed labels")} deleted`);
  const cited = [
    impact.documents > 0 && plural(impact.documents, "PRD or report", "PRDs and reports"),
    impact.milestones > 0 && plural(impact.milestones, "milestone", "milestones"),
    impact.answers > 0 && plural(impact.answers, "Assistant answer", "Assistant answers"),
  ].filter((s): s is string => Boolean(s));
  if (cited.length > 0)
    lines.push(
      `Cited in ${cited.join(", ")}. They stay; the citation shows "Record deleted" without its text, and the statements that relied on it are flagged.`,
    );
  return [...lines, ...extra];
}
