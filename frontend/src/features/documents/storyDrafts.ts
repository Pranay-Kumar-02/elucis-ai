import type { DocStory } from "@/lib/api/types";

/** "As a …, I want to …, so that I can …." followed by its evidence markers. */
export function storyText(story: DocStory): string {
  const cites = story.evidence.map((e) => `[${e}]`).join(" ");
  return `As a ${story.as_a}, I want to ${story.i_want}, so that I can ${story.so_that}. ${cites}`.trim();
}

/** A story as the editor holds it: the evidence as typed ("E1, E3"). */
export interface StoryDraft extends Omit<DocStory, "evidence"> {
  evidence: string;
}

export const toDraft = (s: DocStory): StoryDraft => ({
  ...s,
  criteria: s.criteria.map((c) => ({ ...c })),
  evidence: s.evidence.join(", "),
});

export const fromDraft = (s: StoryDraft): DocStory => ({
  ...s,
  evidence: s.evidence
    .split(/[\s,]+/)
    .map((e) => e.trim().toUpperCase())
    .filter(Boolean),
});
