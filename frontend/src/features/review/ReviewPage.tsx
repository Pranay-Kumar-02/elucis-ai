import { Check, ChevronLeft, ChevronRight, Download, UserCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router";

import { EmptyState } from "@/components/layout/EmptyState";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { PageHeader } from "@/components/layout/PageHeader";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { categoryLabels } from "@/features/analysis/queries";
import { formatDay } from "@/features/imports/labels";
import {
  DISAGREES,
  formatAgreement,
  useReviewItem,
  useReviewQueue,
  useSaveLabel,
} from "@/features/review/queries";
import { FlaggedRecords } from "@/features/review/Flagged";
import { ConflictNotice, LabellingSheets } from "@/features/review/Sheets";
import { sourceTypes } from "@/features/sources/fields";
import { useActiveWorkspace } from "@/features/workspaces/active";
import { api } from "@/lib/api/endpoints";
import type {
  HumanLabelOut,
  LabelIn,
  ModelLabelOut,
  ReviewDetailOut,
  ReviewFilters,
  ReviewItemOut,
} from "@/lib/api/types";
import { cn } from "@/lib/utils";

const sentimentLabels: Record<string, string> = {
  positive: "Positive",
  neutral: "Neutral",
  negative: "Negative",
  mixed: "Mixed",
};
const methodLabels: Record<string, string> = {
  llm: "Local AI model",
  classifier: "Fast classifier",
};
const sourceLabel = (v: string) => sourceTypes.find((t) => t.value === v)?.label ?? v;
const categoryLabel = (v: string | null) => (v ? (categoryLabels[v] ?? v) : "None");
const yesNo = (v: boolean) => (v ? "Yes" : "No");

/** True while the user is typing or choosing in a form control (shortcuts stay out of the way). */
function typing(target: EventTarget | null): boolean {
  return (
    target instanceof HTMLElement &&
    (target.isContentEditable || ["INPUT", "SELECT", "TEXTAREA"].includes(target.tagName))
  );
}

function Kbd({ children }: { children: string }) {
  return (
    <kbd className="ml-1.5 rounded border bg-mist px-1 font-mono text-caption text-ink-3">
      {children}
    </kbd>
  );
}

function disagrees(model: ModelLabelOut): boolean {
  return model.disagreement !== null && model.disagreement > DISAGREES;
}

export function ReviewPage() {
  const { active } = useActiveWorkspace();
  const [filters, setFilters] = useState<ReviewFilters>({
    category: "",
    method: "",
    disagreement: "",
    status: "open",
  });
  const [selected, setSelected] = useState<string | null>(null);
  const queue = useReviewQueue(active?.workspace_id, filters);

  const first = queue.data?.pages[0];
  const items = queue.data?.pages.flatMap((p) => p.items) ?? [];
  const current = items.find((i) => i.record_id === selected) ?? items[0];
  const index = current ? items.indexOf(current) : -1;

  const header = (
    <PageHeader
      title="Review"
      description="Check the labels the analysis gave: first where the fast classifier disagrees on issue or request, then the least certain. Your labels are kept apart from the model's, and no new analysis overwrites them."
      meta={
        first?.run_id
          ? `${first.reviewed.toLocaleString()} of ${first.total.toLocaleString()} reviewed${
              first.conflicts
                ? ` · ${first.conflicts.toLocaleString()} where labellers disagree`
                : ""
            }`
          : undefined
      }
      actions={
        active && first?.run_id ? (
          <Button variant="outline" size="sm" asChild>
            <a href={api.reviewExportUrl(active.workspace_id)} download>
              <Download aria-hidden /> Export reviewed labels
            </a>
          </Button>
        ) : undefined
      }
    />
  );

  if (!active) {
    return (
      <>
        {header}
        <div className="rounded-xl border bg-card">
          <EmptyState
            title="No workspace yet"
            description="Review belongs to a workspace. Create one, import feedback and run the analysis."
            action={
              <Button asChild>
                <Link to="/workspaces">Create a workspace</Link>
              </Button>
            }
          />
        </div>
      </>
    );
  }
  if (queue.isPending) {
    return (
      <>
        {header}
        <Skeleton className="h-96 w-full rounded-xl" aria-label="Loading the review queue" />
      </>
    );
  }
  if (queue.isError) {
    return (
      <>
        {header}
        <ErrorAlert
          error={queue.error}
          title="The review queue could not load"
          onRetry={() => void queue.refetch()}
        />
      </>
    );
  }
  if (!first?.run_id) {
    return (
      <>
        {header}
        <div className="rounded-xl border bg-card">
          <EmptyState
            title="No analysis yet"
            description="Labels to review come from the analysis. Import feedback and run it from the dashboard."
            action={
              <Button asChild>
                <Link to="/">Go to the dashboard</Link>
              </Button>
            }
          />
        </div>
      </>
    );
  }

  const canEdit = active.role !== "viewer";
  const unscored = items.some((i) => i.model.agreement === null);
  const share = first.total ? (first.reviewed / first.total) * 100 : 0;
  const select = (item: ReviewItemOut | undefined) => {
    if (item) setSelected(item.record_id);
  };

  return (
    <>
      {header}
      <div
        className="mb-4 h-1.5 w-full overflow-hidden rounded-full bg-mist"
        role="progressbar"
        aria-label="Records reviewed"
        aria-valuemin={0}
        aria-valuemax={first.total}
        aria-valuenow={first.reviewed}
      >
        <div className="h-full rounded-full bg-lagoon" style={{ width: `${String(share)}%` }} />
      </div>
      <LabellingSheets ws={active.workspace_id} canEdit={canEdit} />
      <FlaggedRecords ws={active.workspace_id} />

      <div className="mb-4 flex flex-wrap items-end gap-3 rounded-xl border bg-card p-4">
        <div className="w-56">
          <Label htmlFor="review-category">Category</Label>
          <NativeSelect
            id="review-category"
            value={filters.category}
            onChange={(e) => {
              setFilters({ ...filters, category: e.target.value });
            }}
          >
            <option value="">All categories</option>
            {Object.entries(categoryLabels).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </NativeSelect>
        </div>
        <div className="w-48">
          <Label htmlFor="review-method">Labelled by</Label>
          <NativeSelect
            id="review-method"
            value={filters.method}
            onChange={(e) => {
              setFilters({ ...filters, method: e.target.value as ReviewFilters["method"] });
            }}
          >
            <option value="">Any method</option>
            <option value="llm">Local AI model</option>
            <option value="classifier">Fast classifier</option>
          </NativeSelect>
        </div>
        <div className="w-56">
          <Label htmlFor="review-disagreement">Disagreement</Label>
          <NativeSelect
            id="review-disagreement"
            value={filters.disagreement}
            onChange={(e) => {
              setFilters({
                ...filters,
                disagreement: e.target.value as ReviewFilters["disagreement"],
              });
            }}
          >
            <option value="">Any</option>
            <option value="issue_request">On issue or request</option>
            <option value="sentiment">On sentiment only</option>
          </NativeSelect>
        </div>
        <div className="w-44">
          <Label htmlFor="review-status">Show</Label>
          <NativeSelect
            id="review-status"
            value={filters.status}
            onChange={(e) => {
              setFilters({ ...filters, status: e.target.value as ReviewFilters["status"] });
            }}
          >
            <option value="open">To review</option>
            <option value="reviewed">Reviewed</option>
            <option value="conflict">Labellers disagree</option>
            <option value="all">All</option>
          </NativeSelect>
        </div>
      </div>

      {unscored && (
        <Alert variant="attention" className="mb-4">
          <AlertTitle>Some labels have no confidence score</AlertTitle>
          <AlertDescription>
            They come from an analysis made before scores were stored, so they are listed last. Run
            the analysis again to put every label in order.
          </AlertDescription>
        </Alert>
      )}

      {items.length === 0 ? (
        <div className="rounded-xl border bg-card">
          <EmptyState
            title={
              first.total === 0
                ? "No labels match these filters"
                : filters.status === "open"
                  ? "Every label here has been reviewed"
                  : "Nothing reviewed here yet"
            }
            description={
              first.total === 0
                ? "Choose another category, method or disagreement."
                : "Change what the queue shows to see other records."
            }
          />
        </div>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
          <section aria-label="Records to review" className="rounded-xl border bg-card">
            <ul className="divide-y">
              {items.map((item) => (
                <li key={item.record_id}>
                  <button
                    type="button"
                    onClick={() => {
                      select(item);
                    }}
                    aria-current={item === current ? "true" : undefined}
                    className={cn(
                      "w-full px-4 py-3 text-left hover:bg-mist/60",
                      item === current && "bg-mist",
                    )}
                  >
                    <p className="line-clamp-2 text-small">{item.text}</p>
                    <p className="mt-1.5 flex flex-wrap items-center gap-2 text-caption text-ink-3">
                      <span>{categoryLabel(item.model.category)}</span>
                      <span aria-hidden>·</span>
                      <span>
                        {formatAgreement(item.model.agreement)
                          ? `${formatAgreement(item.model.agreement) ?? ""} confident`
                          : "No score"}
                      </span>
                      {disagrees(item.model) && (
                        <Badge variant="warning">Classifier disagrees</Badge>
                      )}
                      {item.conflict ? (
                        <Badge variant="warning">Labellers disagree</Badge>
                      ) : (
                        item.human && (
                          <Badge variant="success">
                            <UserCheck aria-hidden /> Reviewed by a person
                          </Badge>
                        )
                      )}
                    </p>
                  </button>
                </li>
              ))}
            </ul>
            {queue.hasNextPage && (
              <div className="border-t p-3">
                <Button
                  variant="ghost"
                  size="sm"
                  className="w-full"
                  disabled={queue.isFetchingNextPage}
                  onClick={() => void queue.fetchNextPage()}
                >
                  {queue.isFetchingNextPage ? "Loading…" : "Show more"}
                </Button>
              </div>
            )}
          </section>
          {current && (
            <ReviewPanel
              key={current.record_id}
              ws={active.workspace_id}
              recordId={current.record_id}
              canEdit={canEdit}
              onPrevious={
                index > 0
                  ? () => {
                      select(items[index - 1]);
                    }
                  : undefined
              }
              onNext={
                index < items.length - 1
                  ? () => {
                      select(items[index + 1]);
                    }
                  : undefined
              }
            />
          )}
        </div>
      )}
    </>
  );
}

function ReviewPanel({
  ws,
  recordId,
  canEdit,
  onPrevious,
  onNext,
}: {
  ws: string;
  recordId: string;
  canEdit: boolean;
  onPrevious: (() => void) | undefined;
  onNext: (() => void) | undefined;
}) {
  const item = useReviewItem(ws, recordId);
  if (item.isPending) {
    return <Skeleton className="h-96 w-full rounded-xl" aria-label="Loading the record" />;
  }
  if (item.isError) {
    return (
      <ErrorAlert
        error={item.error}
        title="The record could not load"
        onRetry={() => void item.refetch()}
      />
    );
  }
  return (
    <ReviewDetail
      key={item.data.human?.version ?? 0}
      ws={ws}
      detail={item.data}
      canEdit={canEdit}
      onPrevious={onPrevious}
      onNext={onNext}
    />
  );
}

/** The form's starting labels: a person's where given (a sheet may leave some out), else the
 * model's. */
function labelOf(
  model: ModelLabelOut,
  human?: HumanLabelOut | null,
): Omit<LabelIn, "base_version"> {
  return {
    category: human?.category ?? model.category ?? "other",
    sentiment: human?.sentiment ?? model.sentiment ?? "neutral",
    is_issue: human?.is_issue ?? model.is_issue,
    is_request: human?.is_request ?? model.is_request,
  };
}

function ReviewDetail({
  ws,
  detail,
  canEdit,
  onPrevious,
  onNext,
}: {
  ws: string;
  detail: ReviewDetailOut;
  canEdit: boolean;
  onPrevious: (() => void) | undefined;
  onNext: (() => void) | undefined;
}) {
  const save = useSaveLabel(ws);
  const [draft, setDraft] = useState(labelOf(detail.model, detail.human));
  const base = detail.human?.version ?? 0;
  const { model, why, human } = detail;

  const submit = (label: Omit<LabelIn, "base_version">) => {
    save.mutate(
      { recordId: detail.record_id, label: { ...label, base_version: base } },
      { onSuccess: () => onNext?.() },
    );
  };
  const accept = () => {
    if (canEdit && !save.isPending && model.category) submit(labelOf(model));
  };
  const saveDraft = () => {
    if (canEdit && !save.isPending) submit(draft);
  };
  // Shortcuts: A accepts the model's labels, S saves the form, N or J next, P or K previous.
  // Re-subscribed on every render so the handler always sees the current record and form.
  useEffect(() => {
    const keys: Record<string, (() => void) | undefined> = {
      a: accept,
      s: saveDraft,
      n: onNext,
      j: onNext,
      p: onPrevious,
      k: onPrevious,
    };
    const onKey = (event: KeyboardEvent) => {
      if (typing(event.target) || event.ctrlKey || event.metaKey || event.altKey) return;
      const run = keys[event.key.toLowerCase()];
      if (run) {
        event.preventDefault();
        run();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
    };
  });

  const classifier = why.classifier;
  return (
    <section aria-label="Record under review" className="space-y-4 rounded-xl border bg-card p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-caption text-ink-3">
          {sourceLabel(detail.source_type)}
          {detail.occurred_at && ` · ${formatDay(detail.occurred_at)}`} · personal data masked
        </p>
        {human && !detail.conflict && (
          <Badge variant="success">
            <UserCheck aria-hidden /> Reviewed by a person
          </Badge>
        )}
      </div>
      {detail.conflict && (
        <ConflictNotice
          labels={detail.conflicting}
          fields={detail.conflict_fields}
          canEdit={canEdit}
        />
      )}
      <blockquote className="rounded-lg bg-mist/60 p-4 font-serif text-body whitespace-pre-wrap">
        {detail.text}
      </blockquote>

      <div>
        <h2 className="text-small font-semibold">What the analysis said</h2>
        <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-small sm:grid-cols-4">
          <dt className="text-ink-3">Category</dt>
          <dd>{categoryLabel(model.category)}</dd>
          <dt className="text-ink-3">Sentiment</dt>
          <dd>
            {model.sentiment ? (sentimentLabels[model.sentiment] ?? model.sentiment) : "None"}
          </dd>
          <dt className="text-ink-3">An issue</dt>
          <dd>{yesNo(model.is_issue)}</dd>
          <dt className="text-ink-3">A feature request</dt>
          <dd>{yesNo(model.is_request)}</dd>
        </dl>
      </div>

      <div className="rounded-lg border p-4 text-small">
        <h2 className="font-semibold">How it was labelled</h2>
        <ul className="mt-2 space-y-1.5 text-ink-2">
          <li>
            {why.method ? (methodLabels[why.method] ?? why.method) : "Not labelled"}
            {why.model && ` (${why.model}`}
            {why.model && why.prompt_version && `, prompt CP-02 ${why.prompt_version}`}
            {why.model && ")"}
            {why.run_finished_at && `, in the analysis of ${formatDay(why.run_finished_at)}`}.
            {why.method === "llm" &&
              " The model picks one category and sentiment per record; it gives no reasons."}
          </li>
          <li>
            Confidence:{" "}
            {formatAgreement(model.agreement) ? (
              <>
                <strong>{formatAgreement(model.agreement)}</strong>, how sure the calibrated
                classifier is of this category. Low means it would have chosen differently.
              </>
            ) : (
              "not measured for this analysis."
            )}
          </li>
          {disagrees(model) && (
            <li>
              <strong>The fast classifier disagrees on issue or request.</strong>{" "}
              {why.classifier_issue !== null && why.classifier_request !== null
                ? `It gives ${formatAgreement(why.classifier_issue) ?? ""} that this is an issue and ${formatAgreement(why.classifier_request) ?? ""} that it is a feature request.`
                : "Check those two first."}
            </li>
          )}
          {classifier && (
            <li>
              The classifier&apos;s top choices:{" "}
              {classifier.category
                .map((a) => `${categoryLabel(a.value)} ${formatAgreement(a.probability) ?? ""}`)
                .join(", ")}
              ; sentiment{" "}
              {classifier.sentiment
                .map(
                  (a) =>
                    `${sentimentLabels[a.value] ?? a.value} ${formatAgreement(a.probability) ?? ""}`,
                )
                .join(", ")}
              .
            </li>
          )}
          {why.theme_name && <li>In the theme “{why.theme_name}”.</li>}
          {why.request_title && <li>In the request group “{why.request_title}”.</li>}
        </ul>
      </div>

      {human && (
        <p className="text-small text-ink-2">
          Version {human.version},{" "}
          {human.source === "labelling_sheet"
            ? `from labelling sheet ${human.sheet_id ?? ""}`
            : `${human.decision === "corrected" ? "corrected" : "accepted"}${
                human.reviewed_by ? ` by ${human.reviewed_by}` : ""
              }`}{" "}
          on {formatDay(human.reviewed_at)}.
          {(human.theme_group ?? human.request_group) &&
            ` Groups: ${[
              human.theme_group && `theme “${human.theme_group}”`,
              human.request_group && `request “${human.request_group}”`,
            ]
              .filter(Boolean)
              .join(", ")}.`}
          {detail.history.length > 1 && ` ${String(detail.history.length)} versions saved.`}
        </p>
      )}

      {canEdit ? (
        <form
          className="space-y-3 border-t pt-4"
          onSubmit={(e) => {
            e.preventDefault();
            submit(draft);
          }}
        >
          <h2 className="text-small font-semibold">Your labels</h2>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <Label htmlFor="label-category">Category</Label>
              <NativeSelect
                id="label-category"
                value={draft.category}
                onChange={(e) => {
                  setDraft({ ...draft, category: e.target.value });
                }}
              >
                {Object.entries(categoryLabels).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </NativeSelect>
            </div>
            <div>
              <Label htmlFor="label-sentiment">Sentiment</Label>
              <NativeSelect
                id="label-sentiment"
                value={draft.sentiment}
                onChange={(e) => {
                  setDraft({ ...draft, sentiment: e.target.value });
                }}
              >
                {Object.entries(sentimentLabels).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </NativeSelect>
            </div>
          </div>
          <div className="flex flex-wrap gap-5 text-small">
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={draft.is_issue}
                onChange={(e) => {
                  setDraft({ ...draft, is_issue: e.target.checked });
                }}
              />
              An issue (bug, usability or performance)
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={draft.is_request}
                onChange={(e) => {
                  setDraft({ ...draft, is_request: e.target.checked });
                }}
              />
              Asks for a feature
            </label>
          </div>
          {save.isError && <ErrorAlert error={save.error} title="The label was not saved" />}
          <div className="flex flex-wrap items-center gap-2">
            <Button type="button" disabled={save.isPending || !model.category} onClick={accept}>
              <Check aria-hidden /> Accept the model&apos;s labels <Kbd>A</Kbd>
            </Button>
            <Button type="submit" variant="outline" disabled={save.isPending}>
              Save my labels <Kbd>S</Kbd>
            </Button>
            <span className="ml-auto flex gap-1">
              <Button
                type="button"
                variant="ghost"
                size="sm"
                disabled={!onPrevious}
                onClick={onPrevious}
              >
                <ChevronLeft aria-hidden /> Previous <Kbd>P</Kbd>
              </Button>
              <Button type="button" variant="ghost" size="sm" disabled={!onNext} onClick={onNext}>
                Next <Kbd>N</Kbd> <ChevronRight aria-hidden />
              </Button>
            </span>
          </div>
        </form>
      ) : (
        <div className="flex flex-wrap items-center gap-2 border-t pt-4">
          <p className="text-small text-ink-3">Owners and Editors can save labels.</p>
          <span className="ml-auto flex gap-1">
            <Button variant="ghost" size="sm" disabled={!onPrevious} onClick={onPrevious}>
              <ChevronLeft aria-hidden /> Previous
            </Button>
            <Button variant="ghost" size="sm" disabled={!onNext} onClick={onNext}>
              Next <ChevronRight aria-hidden />
            </Button>
          </span>
        </div>
      )}
    </section>
  );
}
