import { AlertTriangle, ListChecks, Trash2 } from "lucide-react";
import type { ReactNode } from "react";

import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { useStartStories } from "@/features/documents/queries";
import { storyText, type StoryDraft } from "@/features/documents/storyDrafts";
import type { DocumentDetailOut } from "@/lib/api/types";

/** The PRD's user stories (IMP-71): each cites records of the PRD's evidence, with testable
 * Given/When/Then criteria. Editors can write them, or write them again. */
export function StoriesSection({
  ws,
  doc,
  canEdit,
  statement,
}: {
  ws: string;
  doc: DocumentDetailOut;
  canEdit: boolean;
  statement: (text: string) => ReactNode;
}) {
  const start = useStartStories(ws, doc.id);
  const writing = doc.stories_status === "writing" || start.isPending;
  return (
    <section aria-labelledby="stories-heading" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="stories-heading" className="text-section font-semibold">
          User stories
        </h2>
        {canEdit && (
          <Button
            variant="outline"
            size="sm"
            disabled={writing}
            onClick={() => {
              start.mutate();
            }}
          >
            <ListChecks aria-hidden />
            {doc.stories.length > 0 ? "Write user stories again" : "Write user stories"}
          </Button>
        )}
      </div>
      {start.isError && (
        <ErrorAlert error={start.error} title="The user stories were not started" />
      )}
      {writing ? (
        <div className="space-y-2 rounded-xl border bg-card p-4" role="status">
          <p className="text-body text-ink-2">
            Writing user stories from this PRD's requirements and evidence. This usually takes under
            a minute; the page updates by itself.
          </p>
          <Skeleton className="h-4 w-3/4" />
          <Skeleton className="h-4 w-1/2" />
        </div>
      ) : (
        doc.stories_status === "failed" && (
          <p
            className="flex items-start gap-2 rounded-xl border border-ember/30 bg-ember-soft/50 p-3 text-small text-ink-2"
            role="alert"
          >
            <AlertTriangle className="mt-0.5 size-4 shrink-0 text-ember" aria-hidden />
            The last attempt saved no user stories: the model kept citing records it was not given
            or numbers that are not in the data. Try again.
          </p>
        )
      )}
      {doc.stories.length === 0 ? (
        !writing && (
          <p className="text-small text-ink-3">
            No user stories yet.
            {canEdit && " Write them from this PRD's requirements; each one cites its evidence."}
          </p>
        )
      ) : (
        <ol className="space-y-3">
          {doc.stories.map((story, n) => (
            <li key={n} className="space-y-3 rounded-xl border bg-card p-4">
              <h3 className="text-caption font-semibold tracking-wide text-ink-3 uppercase">
                Story {n + 1}
              </h3>
              <div className="text-body text-ink-2">{statement(storyText(story))}</div>
              <div className="space-y-1.5">
                <p className="text-small font-medium text-ink">Acceptance criteria</p>
                <ul className="list-disc space-y-1.5 pl-5 text-small text-ink-2 marker:text-ink-3">
                  {story.criteria.map((c, i) => (
                    <li key={i}>
                      <strong className="font-semibold text-ink">Given</strong> {c.given},{" "}
                      <strong className="font-semibold text-ink">when</strong> {c.when},{" "}
                      <strong className="font-semibold text-ink">then</strong> {c.then}.
                    </li>
                  ))}
                </ul>
              </div>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function Field({
  id,
  label,
  value,
  onChange,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (v: string) => void;
}) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Input
        id={id}
        value={value}
        required
        maxLength={300}
        onChange={(e) => {
          onChange(e.target.value);
        }}
      />
    </div>
  );
}

/** Edit each story's sentence, its evidence markers and its criteria, or remove it. */
export function StoriesEditor({
  stories,
  onChange,
}: {
  stories: StoryDraft[];
  onChange: (next: StoryDraft[]) => void;
}) {
  if (stories.length === 0) return null;
  const update = (n: number, patch: Partial<StoryDraft>) => {
    onChange(stories.map((s, i) => (i === n ? { ...s, ...patch } : s)));
  };
  return (
    <fieldset className="space-y-4">
      <legend className="text-section font-semibold">User stories</legend>
      <p className="text-small text-ink-3">
        Evidence takes markers from the evidence records, such as E1, E3. Citations are checked
        again when you save.
      </p>
      {stories.map((s, n) => (
        <div key={n} className="space-y-3 rounded-xl border bg-card p-4">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-body font-semibold">Story {n + 1}</h3>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => {
                onChange(stories.filter((_, i) => i !== n));
              }}
            >
              <Trash2 aria-hidden /> Remove story {n + 1}
            </Button>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field
              id={`story-${String(n)}-as-a`}
              label="As a"
              value={s.as_a}
              onChange={(v) => {
                update(n, { as_a: v });
              }}
            />
            <Field
              id={`story-${String(n)}-evidence`}
              label="Evidence markers"
              value={s.evidence}
              onChange={(v) => {
                update(n, { evidence: v });
              }}
            />
          </div>
          <Field
            id={`story-${String(n)}-i-want`}
            label="I want to"
            value={s.i_want}
            onChange={(v) => {
              update(n, { i_want: v });
            }}
          />
          <Field
            id={`story-${String(n)}-so-that`}
            label="So that I can"
            value={s.so_that}
            onChange={(v) => {
              update(n, { so_that: v });
            }}
          />
          {s.criteria.map((c, i) => (
            <div key={i} className="space-y-3 rounded-lg border border-hairline p-3">
              {(["given", "when", "then"] as const).map((part) => (
                <Field
                  key={part}
                  id={`story-${String(n)}-criterion-${String(i)}-${part}`}
                  label={`Criterion ${String(i + 1)}: ${part[0]?.toUpperCase() ?? ""}${part.slice(1)}`}
                  value={c[part]}
                  onChange={(v) => {
                    update(n, {
                      criteria: s.criteria.map((x, j) => (j === i ? { ...x, [part]: v } : x)),
                    });
                  }}
                />
              ))}
            </div>
          ))}
        </div>
      ))}
    </fieldset>
  );
}
