import { AlertTriangle, Check, Pencil, RotateCcw, Sparkles, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";

import { SectionBody, Statement } from "@/components/evidence/CitedText";
import { FactChip } from "@/components/evidence/Chips";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { RecordDrawer } from "@/features/insights/RecordDrawer";
import {
  LANES,
  useMilestones,
  useSuggestMilestones,
  useUpdateMilestone,
} from "@/features/roadmap/queries";
import type { DocEvidence, MilestoneIn, MilestoneOut, RoadmapOut } from "@/lib/api/types";

const laneName = { now: "Now", next: "Next", later: "Later", unscheduled: "Unscheduled" };
const statusLabel = { suggested: "Suggested", accepted: "Accepted", dismissed: "Dismissed" };
const reasonLabel = {
  shared_records: "Shared records",
  dependency: "Dependency",
  shared_metric: "Shared metric",
  priority: "Priority",
  risk: "Risk",
};

function weeks(n: number) {
  const value = Number.isInteger(n) ? String(n) : n.toFixed(1);
  return `${value} week${n === 1 ? "" : "s"}`;
}

function Editor({
  milestone,
  roadmap,
  saving,
  onSave,
  onCancel,
}: {
  milestone: MilestoneOut;
  roadmap: RoadmapOut;
  saving: boolean;
  onSave: (body: MilestoneIn) => void;
  onCancel: () => void;
}) {
  const [title, setTitle] = useState(milestone.title);
  const [goal, setGoal] = useState(milestone.goal);
  const [rationale, setRationale] = useState(milestone.rationale);
  const [items, setItems] = useState(new Set(milestone.items.map((i) => i.item_id)));
  const all = LANES.filter((l) => l !== "unscheduled").flatMap((l) => roadmap.lanes[l]);
  const id = milestone.id;
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        onSave({ title, goal, rationale, item_ids: [...items] });
      }}
    >
      <div className="space-y-1.5">
        <Label htmlFor={`title-${id}`}>Name</Label>
        <Input
          id={`title-${id}`}
          value={title}
          maxLength={120}
          required
          onChange={(e) => {
            setTitle(e.target.value);
          }}
        />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor={`goal-${id}`}>Goal</Label>
        <Textarea
          id={`goal-${id}`}
          rows={3}
          value={goal}
          onChange={(e) => {
            setGoal(e.target.value);
          }}
        />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor={`rationale-${id}`}>Why these belong together</Label>
        <Textarea
          id={`rationale-${id}`}
          rows={3}
          value={rationale}
          onChange={(e) => {
            setRationale(e.target.value);
          }}
        />
        <p className="text-caption text-ink-3">
          One statement per line, starting with “- ”. Cite records as [E1]; citations are checked
          again when you save.
        </p>
      </div>
      <fieldset className="space-y-1.5">
        <legend className="text-small font-medium">Items</legend>
        {all.map((item) => (
          <label key={item.item_id} className="flex items-center gap-2 text-small text-ink-2">
            <input
              type="checkbox"
              checked={items.has(item.item_id)}
              onChange={(e) => {
                const next = new Set(items);
                if (e.target.checked) next.add(item.item_id);
                else next.delete(item.item_id);
                setItems(next);
              }}
            />
            {item.title}
          </label>
        ))}
      </fieldset>
      <div className="flex gap-2">
        <Button type="submit" disabled={saving || items.size === 0 || !title.trim()}>
          {saving ? "Saving…" : "Save"}
        </Button>
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function MilestoneCard({
  ws,
  roadmap,
  milestone,
  canEdit,
}: {
  ws: string;
  roadmap: RoadmapOut;
  milestone: MilestoneOut;
  canEdit: boolean;
}) {
  const update = useUpdateMilestone(ws, roadmap.id);
  const [editing, setEditing] = useState(false);
  const [openRecord, setOpenRecord] = useState<string | null>(null);
  const evidence = new Map<string, DocEvidence>(milestone.evidence.map((e) => [e.code, e]));
  const save = (body: MilestoneIn) => {
    update.mutate(
      { milestoneId: milestone.id, body },
      {
        onSuccess: () => {
          setEditing(false);
        },
      },
    );
  };
  const inline = (t: string) => (
    <Statement text={t} evidence={evidence} showAll={false} onOpen={setOpenRecord} />
  );
  const dismissed = milestone.status === "dismissed";
  return (
    <li className="rounded-xl border bg-card p-5" aria-label={milestone.title}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <p className="text-caption text-ink-3">
            {laneName[milestone.lane]} · {milestone.items.length} item
            {milestone.items.length === 1 ? "" : "s"} · {weeks(milestone.effort_weeks)}
          </p>
          <h3 className="text-body font-semibold">{milestone.title}</h3>
        </div>
        <div className="flex items-center gap-2">
          {milestone.edited && <Badge variant="outline">Edited</Badge>}
          <Badge
            variant={
              milestone.status === "accepted"
                ? "success"
                : milestone.status === "dismissed"
                  ? "outline"
                  : "evidence"
            }
          >
            {statusLabel[milestone.status]}
          </Badge>
        </div>
      </div>
      {update.isError && (
        <div className="mt-3">
          <ErrorAlert error={update.error} title="The change was not saved" />
        </div>
      )}
      {editing ? (
        <div className="mt-4">
          <Editor
            milestone={milestone}
            roadmap={roadmap}
            saving={update.isPending}
            onSave={save}
            onCancel={() => {
              setEditing(false);
            }}
          />
        </div>
      ) : (
        !dismissed && (
          <div className="mt-4 space-y-4">
            {milestone.written || milestone.goal || milestone.rationale ? (
              <>
                <div>
                  <h4 className="mb-1.5 text-small font-medium text-ink-2">Goal</h4>
                  <SectionBody markdown={milestone.goal} inline={inline} />
                </div>
                <div>
                  <h4 className="mb-1.5 text-small font-medium text-ink-2">
                    Why these belong together
                  </h4>
                  <SectionBody markdown={milestone.rationale} inline={inline} />
                </div>
              </>
            ) : (
              <p className="flex items-start gap-2 rounded-lg bg-background px-3 py-2 text-small text-ink-2">
                <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0 text-warning" />
                The model&apos;s goal for this group did not pass the evidence checks, so none is
                shown. The grouping below is computed and still holds; an Editor can write the goal.
              </p>
            )}
            {milestone.issues.length > 0 && (
              <ul className="space-y-1 rounded-lg bg-warning/10 px-3 py-2 text-small text-warning">
                {milestone.issues.map((issue, i) => (
                  <li key={i}>{issue.detail}</li>
                ))}
              </ul>
            )}
            <div>
              <h4 className="mb-1.5 text-small font-medium text-ink-2">How they were grouped</h4>
              <ul className="space-y-1.5 text-small text-ink-2">
                {milestone.reasons.map((r, i) => (
                  <li key={i} className="flex flex-wrap items-baseline gap-2">
                    <FactChip className={r.kind === "risk" ? "text-warning" : ""}>
                      {reasonLabel[r.kind]}
                    </FactChip>
                    {r.text}
                  </li>
                ))}
              </ul>
            </div>
            <div>
              <h4 className="mb-1.5 text-small font-medium text-ink-2">Items</h4>
              <ul className="space-y-1 text-small">
                {milestone.items.map((item) => (
                  <li key={item.item_id} className="flex flex-wrap items-baseline gap-2">
                    <Link
                      to={`/priorities?item=${item.source_id}`}
                      className="font-medium text-accent-text underline-offset-4 hover:underline"
                    >
                      {item.title}
                    </Link>
                    <span className="text-ink-3">
                      {item.rank ? `rank ${String(item.rank)}` : "not in the current analysis"} ·{" "}
                      {weeks(item.effort_weeks)}
                      {item.lane !== milestone.lane && ` · moved to ${laneName[item.lane]}`}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        )
      )}
      {canEdit && !editing && (
        <div className="mt-4 flex flex-wrap gap-2">
          {milestone.status !== "accepted" && (
            <Button
              size="sm"
              disabled={update.isPending}
              onClick={() => {
                save({ status: "accepted" });
              }}
            >
              <Check aria-hidden /> Accept
            </Button>
          )}
          {!dismissed && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                setEditing(true);
              }}
            >
              <Pencil aria-hidden /> Edit
            </Button>
          )}
          {milestone.status === "suggested" ? (
            <Button
              size="sm"
              variant="outline"
              disabled={update.isPending}
              onClick={() => {
                save({ status: "dismissed" });
              }}
            >
              <X aria-hidden /> Dismiss
            </Button>
          ) : (
            <Button
              size="sm"
              variant="outline"
              disabled={update.isPending}
              onClick={() => {
                save({ status: "suggested" });
              }}
            >
              <RotateCcw aria-hidden /> Back to suggested
            </Button>
          )}
        </div>
      )}
      <RecordDrawer
        ws={ws}
        recordId={openRecord}
        onClose={() => {
          setOpenRecord(null);
        }}
      />
    </li>
  );
}

/** Milestone suggestions (IMP-75): releases grouped by the product, worded by the model. */
export function Milestones({
  ws,
  roadmap,
  canEdit,
}: {
  ws: string;
  roadmap: RoadmapOut;
  canEdit: boolean;
}) {
  const query = useMilestones(ws, roadmap.id);
  const suggest = useSuggestMilestones(ws, roadmap.id);
  const data = query.data;
  const busy = Boolean(data?.generating) || suggest.isPending;
  return (
    <section aria-labelledby="milestones" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="max-w-3xl space-y-1">
          <h2 id="milestones" className="text-section font-semibold">
            Milestones
          </h2>
          <p className="text-small text-ink-3">
            Releases grouped from Now, Next and Later: items that share customer records, depend on
            each other or share a linked metric go together, then the rest by priority within the
            lane capacity. The local model writes only each name, goal and rationale, and every
            statement cites customer records.
          </p>
        </div>
        {canEdit && (
          <Button
            disabled={busy}
            onClick={() => {
              suggest.mutate();
            }}
          >
            <Sparkles aria-hidden />
            {busy
              ? "Suggesting…"
              : data?.milestones.length
                ? "Suggest again"
                : "Suggest milestones"}
          </Button>
        )}
      </div>
      {suggest.isError && (
        <ErrorAlert error={suggest.error} title="Milestones could not be suggested" />
      )}
      {query.isError ? (
        <ErrorAlert
          error={query.error}
          title="Milestones could not load"
          onRetry={() => void query.refetch()}
        />
      ) : !data ? (
        <Skeleton className="h-40 w-full rounded-xl" aria-label="Loading milestones" />
      ) : (
        <>
          <div aria-live="polite" className="space-y-2">
            {data.generating && (
              <p className="rounded-lg bg-background px-3 py-2 text-small text-ink-2">
                Suggesting milestones. The local model words one milestone at a time; this page
                updates when they are ready.
              </p>
            )}
            {!data.generating && data.last_run === "failed" && (
              <p className="rounded-lg bg-warning/10 px-3 py-2 text-small text-warning">
                The last suggestion run failed. Nothing was changed; try again.
              </p>
            )}
            {!data.generating && data.last_run === "succeeded_with_errors" && (
              <p className="rounded-lg bg-background px-3 py-2 text-small text-ink-2">
                Some goals did not pass the evidence checks and are not shown; their grouping is.
              </p>
            )}
          </div>
          {data.milestones.length === 0 ? (
            !data.generating && (
              <p className="rounded-xl border border-dashed px-4 py-6 text-center text-small text-ink-3">
                {canEdit
                  ? "No milestones yet. Suggest them from this roadmap."
                  : "No milestones yet. An Editor can suggest them."}
              </p>
            )
          ) : (
            <ol className="space-y-3">
              {data.milestones.map((m) => (
                <MilestoneCard
                  key={m.id}
                  ws={ws}
                  roadmap={roadmap}
                  milestone={m}
                  canEdit={canEdit}
                />
              ))}
            </ol>
          )}
        </>
      )}
    </section>
  );
}
