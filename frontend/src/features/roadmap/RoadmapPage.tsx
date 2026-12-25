import { ArrowDown, ArrowUp, FileText, GripVertical } from "lucide-react";
import { useState, type DragEvent } from "react";
import { Link } from "react-router";

import { PainBadge } from "@/components/evidence/Chips";
import { EmptyState } from "@/components/layout/EmptyState";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { GeneratePrdButton } from "@/features/documents/GeneratePrdButton";
import { ApprovalPanel } from "@/features/approvals/ApprovalPanel";
import { formatWhen } from "@/features/imports/labels";
import { Milestones } from "@/features/roadmap/Milestones";
import {
  LANES,
  useDecideRoadmap,
  useMoveItem,
  useProposeRoadmap,
  useRoadmap,
  useRoadmaps,
  type Move,
} from "@/features/roadmap/queries";
import { useActiveWorkspace } from "@/features/workspaces/active";
import type { RoadmapItemOut, RoadmapLane, RoadmapOut } from "@/lib/api/types";
import { cn } from "@/lib/utils";

const laneName: Record<RoadmapLane, string> = {
  now: "Now",
  next: "Next",
  later: "Later",
  unscheduled: "Unscheduled",
};
const prdStatus: Record<string, string> = {
  generating: "being written",
  draft: "draft",
  approved: "approved",
  generation_failed: "not written",
};

function weeks(n: number) {
  const value = Number.isInteger(n) ? String(n) : n.toFixed(1);
  return `${value} week${n === 1 ? "" : "s"}`;
}

function ProposeForm({ ws, again }: { ws: string; again: boolean }) {
  const [capacity, setCapacity] = useState("6");
  const propose = useProposeRoadmap(ws);
  const value = Number(capacity);
  const valid = Number.isFinite(value) && value > 0 && value <= 104;
  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        propose.mutate({ capacity_per_lane_weeks: value });
      }}
    >
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="capacity">Capacity per lane (person-weeks)</Label>
          <Input
            id="capacity"
            type="number"
            inputMode="decimal"
            min={0.5}
            max={104}
            step={0.5}
            className="w-32"
            value={capacity}
            onChange={(e) => {
              setCapacity(e.target.value);
            }}
          />
        </div>
        <Button
          type="submit"
          variant={again ? "outline" : "default"}
          disabled={!valid || propose.isPending}
        >
          {propose.isPending ? "Proposing…" : again ? "Propose a new roadmap" : "Propose roadmap"}
        </Button>
      </div>
      <p className="text-small text-ink-3">
        The top 12 priorities, in rank order, fill Now up to its capacity, then Next, then Later. An
        item larger than the capacity gets a lane to itself.
        {again && " This roadmap and your moves on it are kept."}
      </p>
      {propose.isError && (
        <ErrorAlert error={propose.error} title="The roadmap could not be proposed" />
      )}
    </form>
  );
}

function Card({
  item,
  index,
  lane,
  laneSize,
  canEdit,
  dropBefore,
  onMove,
  onDragStart,
  onDragOver,
}: {
  item: RoadmapItemOut;
  index: number;
  lane: RoadmapLane;
  laneSize: number;
  canEdit: boolean;
  dropBefore: boolean;
  onMove: (move: Move) => void;
  onDragStart: (e: DragEvent, item: RoadmapItemOut) => void;
  onDragOver: (e: DragEvent, position: number) => void;
}) {
  return (
    <li
      draggable={canEdit}
      onDragStart={(e) => {
        onDragStart(e, item);
      }}
      onDragOver={(e) => {
        const box = e.currentTarget.getBoundingClientRect();
        onDragOver(e, e.clientY < box.top + box.height / 2 ? index : index + 1);
      }}
      className={cn(
        "relative rounded-xl border bg-card p-4",
        canEdit && "cursor-grab active:cursor-grabbing",
        dropBefore &&
          "before:absolute before:inset-x-2 before:-top-2 before:h-0.5 before:rounded-full before:bg-lagoon",
      )}
      aria-label={item.title}
    >
      <div className="flex items-start gap-2">
        {canEdit && <GripVertical className="mt-0.5 size-4 shrink-0 text-ink-3" aria-hidden />}
        <div className="min-w-0 flex-1 space-y-2">
          <p className="flex flex-wrap items-center gap-2 text-caption text-ink-3">
            {item.kind === "theme" ? (
              <PainBadge />
            ) : (
              <span className="rounded-full bg-lagoon-tint px-2.5 py-0.5 font-medium text-lagoon">
                Feature request
              </span>
            )}
            {item.rank !== null && <span>Rank {item.rank}</span>}
            {item.manual_position && (
              <span className="rounded-full bg-mist px-2 py-0.5 text-caption text-ink-3">
                Placed by hand
              </span>
            )}
            {item.carried_over && (
              <span className="rounded-full bg-mist px-2 py-0.5 text-caption text-ink-3">
                Carried over from previous run
              </span>
            )}
          </p>
          <h3 className="text-body font-semibold text-ink">{item.title}</h3>
          <p className="text-small text-ink-2">
            {item.in_current_run ? (
              <>
                Score {item.score} · {item.record_count?.toLocaleString()} records ·{" "}
              </>
            ) : (
              <>
                {item.carried_over
                  ? "Carried over, but not among the latest priorities, so no current score"
                  : "No longer present in the latest analysis, so no current score"}{" "}
                ·{" "}
              </>
            )}
            {weeks(item.effort_weeks)}{" "}
            <span className="text-ink-3">
              ({item.effort_origin === "person" ? "estimated" : "default"})
            </span>
          </p>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-small">
            {item.in_current_run && (
              <Link
                to={`/priorities?item=${item.source_id}`}
                className="font-medium text-lagoon underline-offset-4 hover:underline"
              >
                Score and evidence
              </Link>
            )}
            {item.prd ? (
              <Link
                to={`/prds/${item.prd.id}`}
                className="inline-flex items-center gap-1 font-medium text-lagoon underline-offset-4 hover:underline"
              >
                <FileText className="size-3.5" aria-hidden /> PRD (
                {prdStatus[item.prd.status] ?? item.prd.status})
              </Link>
            ) : (
              item.in_current_run && <GeneratePrdButton kind={item.kind} id={item.source_id} />
            )}
          </div>
          {canEdit && (
            <div className="flex flex-wrap items-center gap-1 pt-1">
              <Button
                type="button"
                size="icon"
                variant="ghost"
                className="size-7"
                aria-label={`Move ${item.title} up`}
                disabled={index === 0}
                onClick={() => {
                  onMove({ itemId: item.item_id, lane, position: index - 1 });
                }}
              >
                <ArrowUp aria-hidden />
              </Button>
              <Button
                type="button"
                size="icon"
                variant="ghost"
                className="size-7"
                aria-label={`Move ${item.title} down`}
                disabled={index === laneSize - 1}
                onClick={() => {
                  onMove({ itemId: item.item_id, lane, position: index + 1 });
                }}
              >
                <ArrowDown aria-hidden />
              </Button>
              <select
                aria-label={`Lane for ${item.title}`}
                className="ml-auto h-7 rounded-md border bg-card px-2 text-caption text-ink-2"
                value={lane}
                onChange={(e) => {
                  onMove({
                    itemId: item.item_id,
                    lane: e.target.value as RoadmapLane,
                    position: 999,
                  });
                }}
              >
                {LANES.map((l) => (
                  <option key={l} value={l}>
                    {laneName[l]}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>
      </div>
    </li>
  );
}

function Board({ ws, roadmap, canEdit }: { ws: string; roadmap: RoadmapOut; canEdit: boolean }) {
  const move = useMoveItem(ws, roadmap.id);
  const [dragging, setDragging] = useState<{ id: string; lane: RoadmapLane; index: number } | null>(
    null,
  );
  const [target, setTarget] = useState<{ lane: RoadmapLane; position: number } | null>(null);
  const capacity = roadmap.capacity_per_lane_weeks;
  const shown = LANES.filter((l) => l !== "unscheduled" || roadmap.lanes.unscheduled.length > 0);

  const drop = () => {
    if (dragging && target) {
      // The server removes the item before inserting it, so a later slot in its own lane
      // moves up by one.
      const sameLaneLater = dragging.lane === target.lane && dragging.index < target.position;
      const position = sameLaneLater ? target.position - 1 : target.position;
      if (!(dragging.lane === target.lane && dragging.index === position)) {
        move.mutate({ itemId: dragging.id, lane: target.lane, position });
      }
    }
    setDragging(null);
    setTarget(null);
  };

  return (
    <div className="space-y-4">
      {move.isError && (
        <ErrorAlert error={move.error} title="The move was not saved, so the item went back" />
      )}
      <div className={cn("grid gap-4", shown.length === 4 ? "lg:grid-cols-4" : "lg:grid-cols-3")}>
        {shown.map((lane) => {
          const items = roadmap.lanes[lane];
          const total = roadmap.lane_weeks[lane];
          const over = lane !== "later" && lane !== "unscheduled" && total > capacity;
          return (
            <section
              key={lane}
              aria-labelledby={`lane-${lane}`}
              className={cn(
                "rounded-2xl border bg-mist/60 p-3",
                target?.lane === lane && "border-lagoon",
              )}
              onDragOver={(e) => {
                if (!dragging) return;
                e.preventDefault();
                if (target?.lane !== lane) setTarget({ lane, position: items.length });
              }}
              onDrop={(e) => {
                e.preventDefault();
                drop();
              }}
            >
              <header className="flex items-baseline justify-between gap-2 px-1 pb-3">
                <h2 id={`lane-${lane}`} className="text-section font-semibold">
                  {laneName[lane]}
                </h2>
                <p className={cn("text-caption", over ? "font-medium text-ember" : "text-ink-3")}>
                  {lane === "later" || lane === "unscheduled"
                    ? weeks(total)
                    : `${weeks(total)} of ${weeks(capacity)}`}
                  {over && " · over capacity"}
                </p>
              </header>
              <ol className="space-y-3">
                {items.map((item, index) => (
                  <Card
                    key={item.item_id}
                    item={item}
                    index={index}
                    lane={lane}
                    laneSize={items.length}
                    canEdit={canEdit && !move.isPending}
                    dropBefore={
                      dragging !== null && target?.lane === lane && target.position === index
                    }
                    onMove={(m) => {
                      move.mutate(m);
                    }}
                    onDragStart={(e, it) => {
                      e.dataTransfer.effectAllowed = "move";
                      e.dataTransfer.setData("text/plain", it.item_id);
                      setDragging({ id: it.item_id, lane, index });
                    }}
                    onDragOver={(e, position) => {
                      if (!dragging) return;
                      e.preventDefault();
                      e.stopPropagation();
                      if (target?.lane !== lane || target.position !== position) {
                        setTarget({ lane, position });
                      }
                    }}
                  />
                ))}
                {items.length === 0 && (
                  <li className="rounded-xl border border-dashed px-4 py-6 text-center text-small text-ink-3">
                    {canEdit ? "Drag an item here." : "Nothing here yet."}
                  </li>
                )}
                {dragging &&
                  target?.lane === lane &&
                  target.position === items.length &&
                  items.length > 0 && <li aria-hidden className="h-0.5 rounded-full bg-lagoon" />}
              </ol>
            </section>
          );
        })}
      </div>
    </div>
  );
}

function Approval({ ws, roadmap, canEdit }: { ws: string; roadmap: RoadmapOut; canEdit: boolean }) {
  const approved = roadmap.status === "approved";
  return (
    <ApprovalPanel
      status={approved ? "approved" : "draft"}
      last={roadmap.last_decision}
      decisions={roadmap.decisions}
      canDecide={canEdit && !approved}
      hint={
        canEdit
          ? "Moving an item, or changing an effort or an accepted milestone, returns an approved roadmap to draft."
          : undefined
      }
      decide={useDecideRoadmap(ws, roadmap)}
    />
  );
}

/** Roadmap (UI-10; IMP-52): the newest roadmap of the workspace as Now, Next and Later lanes. */
export function RoadmapPage() {
  const { active } = useActiveWorkspace();
  const ws = active?.workspace_id ?? "";
  const canEdit = Boolean(active) && active?.role !== "viewer";
  const list = useRoadmaps(active?.workspace_id);
  const newest = list.data?.items[0];
  const roadmap = useRoadmap(ws, newest?.id);
  return (
    <>
      <PageHeader
        title="Roadmap"
        description="The top priorities placed in Now, Next and Later by score and effort. Drag items, or use the arrows and lane menu, to reorder; your placements are kept."
      />
      {!active ? (
        <div className="rounded-xl border bg-card">
          <EmptyState title="No workspace yet" description="A roadmap belongs to a workspace." />
        </div>
      ) : list.isPending || (newest && roadmap.isPending) ? (
        <Skeleton className="h-96 w-full rounded-xl" aria-label="Loading the roadmap" />
      ) : list.isError ? (
        <ErrorAlert
          error={list.error}
          title="The roadmap could not load"
          onRetry={() => void list.refetch()}
        />
      ) : roadmap.isError ? (
        <ErrorAlert
          error={roadmap.error}
          title="The roadmap could not load"
          onRetry={() => void roadmap.refetch()}
        />
      ) : !roadmap.data ? (
        <div className="space-y-6 rounded-xl border bg-card p-6">
          <EmptyState
            title="No roadmap yet"
            description={
              canEdit
                ? "Propose one from the current priorities, then reorder it."
                : "An Editor can propose one from the current priorities."
            }
          />
          {canEdit && <ProposeForm ws={ws} again={false} />}
        </div>
      ) : (
        <div className="space-y-6">
          <p className="text-small text-ink-3">
            {roadmap.data.name} · proposed {formatWhen(roadmap.data.created_at)} · capacity{" "}
            {weeks(roadmap.data.capacity_per_lane_weeks)} per lane. Efforts come from Priorities;
            change an estimate there.
          </p>
          <Approval key={roadmap.data.id} ws={ws} roadmap={roadmap.data} canEdit={canEdit} />
          <Board ws={ws} roadmap={roadmap.data} canEdit={canEdit} />
          <Milestones ws={ws} roadmap={roadmap.data} canEdit={canEdit} />
          {canEdit && (
            <div className="rounded-xl border bg-card p-5">
              <ProposeForm ws={ws} again />
            </div>
          )}
        </div>
      )}
    </>
  );
}
