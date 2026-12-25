import { AlertTriangle, ArrowLeft, Download, Pencil, Quote } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router";

import { PainBadge } from "@/components/evidence/Chips";
import { sourceNoun } from "@/components/evidence/citations";
import { SectionBody, Statement } from "@/components/evidence/CitedText";
import { DeletedQuote } from "@/components/evidence/DeletedQuote";
import { PullQuote } from "@/components/evidence/PullQuote";
import { EmptyState } from "@/components/layout/EmptyState";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { tokensText } from "@/components/usage/format";
import { ApprovalPanel } from "@/features/approvals/ApprovalPanel";
import { useDecideDocument, useDocument, useSaveDocument } from "@/features/documents/queries";
import { fromDraft, toDraft } from "@/features/documents/storyDrafts";
import { StoriesEditor, StoriesSection } from "@/features/documents/Stories";
import { formatDay, formatWhen } from "@/features/imports/labels";
import { RecordDrawer } from "@/features/insights/RecordDrawer";
import { useActiveWorkspace } from "@/features/workspaces/active";
import { api } from "@/lib/api/endpoints";
import type { DocumentDetailOut } from "@/lib/api/types";

function Editor({ ws, doc, onDone }: { ws: string; doc: DocumentDetailOut; onDone: () => void }) {
  const [title, setTitle] = useState(doc.title);
  const [texts, setTexts] = useState(doc.sections.map((s) => s.markdown));
  const [stories, setStories] = useState(doc.stories.map(toDraft));
  const save = useSaveDocument(ws, doc.id);
  return (
    <form
      className="space-y-6"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate(
          {
            base_version: doc.current_version,
            title,
            sections: doc.sections.map((s, i) => ({ key: s.key, markdown: texts[i] ?? "" })),
            stories: stories.map(fromDraft),
          },
          { onSuccess: onDone },
        );
      }}
    >
      <div className="space-y-2">
        <Label htmlFor="prd-title">Title</Label>
        <Input
          id="prd-title"
          value={title}
          required
          maxLength={200}
          onChange={(e) => {
            setTitle(e.target.value);
          }}
        />
      </div>
      <p className="text-small text-ink-3">
        Keep one statement per line in Problem and Evidence, each ending with its evidence markers
        such as [E3]. Citations are checked again when you save.
      </p>
      {doc.sections.map((s, i) => (
        <div key={s.key} className="space-y-2">
          <Label htmlFor={`section-${s.key}`}>{s.title}</Label>
          <Textarea
            id={`section-${s.key}`}
            className="min-h-28 font-mono text-small"
            value={texts[i] ?? ""}
            onChange={(e) => {
              const next = [...texts];
              next[i] = e.target.value;
              setTexts(next);
            }}
          />
        </div>
      ))}
      <StoriesEditor stories={stories} onChange={setStories} />
      {save.isError && <ErrorAlert error={save.error} title="Your changes were not saved" />}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={save.isPending || !title.trim()}>
          {save.isPending ? "Saving…" : "Save as a new version"}
        </Button>
        <Button type="button" variant="ghost" onClick={onDone} disabled={save.isPending}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function Reader({ ws, doc }: { ws: string; doc: DocumentDetailOut }) {
  const { active } = useActiveWorkspace();
  const [editing, setEditing] = useState(false);
  const [openRecord, setOpenRecord] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);
  const evidence = new Map(doc.evidence.map((e) => [e.code, e]));
  const inline = (t: string) => (
    <Statement text={t} evidence={evidence} showAll={showAll} onOpen={setOpenRecord} />
  );
  const canEdit = active?.role !== "viewer";
  const decide = useDecideDocument(ws, doc);
  const flags = doc.issues_list.map((i) => {
    const section =
      doc.sections.find((s) => s.key === i.section)?.title ??
      (i.section === "stories" ? "User stories" : i.section);
    return { id: i.id, text: `${section}: ${i.detail}` };
  });
  return (
    <>
      <RecordDrawer
        ws={ws}
        recordId={openRecord}
        onClose={() => {
          setOpenRecord(null);
        }}
      />
      <article className="space-y-8" aria-labelledby="prd-heading">
        <header className="space-y-3">
          <p className="flex flex-wrap items-center gap-2 text-small text-ink-3">
            {doc.source_kind === "theme" ? <PainBadge /> : <span>Feature request</span>}
            From “{doc.source_title}” · Version {doc.current_version}
            {doc.updated_at && <> · saved {formatWhen(doc.updated_at)}</>}
            {!doc.source_in_current_run && (
              <span
                className="rounded-full bg-mist px-2 py-0.5 text-caption text-ink-3"
                title="The pain point or request group this PRD was written from is not in the latest analysis. The PRD and its evidence are unchanged."
              >
                Not in the latest analysis
              </span>
            )}
          </p>
          <h1 id="prd-heading" className="text-page font-semibold tracking-[-0.02em]">
            {doc.title}
          </h1>
          <p className="text-small text-ink-3">
            {doc.status === "approved" ? "Written" : "Draft written"} by{" "}
            {doc.model ?? "the local model"} (prompt CP-06 {doc.prompt_version}
            {doc.stories_prompt_version && `, stories ${doc.stories_prompt_version}`}) from masked
            customer feedback. Check every statement against its evidence: hover a marker, open its
            quotes, or show every quote.
            {doc.tokens && ` Model tokens: ${tokensText(doc.tokens)}.`}
          </p>
          {!editing && (
            <div className="flex flex-wrap gap-2">
              {canEdit && (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setEditing(true);
                  }}
                >
                  <Pencil aria-hidden /> Edit
                </Button>
              )}
              <Button
                variant="outline"
                size="sm"
                aria-pressed={showAll}
                onClick={() => {
                  setShowAll(!showAll);
                }}
              >
                <Quote aria-hidden /> {showAll ? "Hide quotes" : "Show every quote"}
              </Button>
              <Button variant="outline" size="sm" asChild>
                <a href={api.documentExportUrl(ws, doc.id)} download>
                  <Download aria-hidden /> Export Markdown
                </a>
              </Button>
            </div>
          )}
        </header>

        {doc.issues_list.length > 0 ? (
          <section
            aria-labelledby="flags-heading"
            className="rounded-xl border border-ember/30 bg-ember-soft/50 p-4"
          >
            <h2
              id="flags-heading"
              className="flex items-center gap-2 text-body font-semibold text-ember"
            >
              <AlertTriangle className="size-4" aria-hidden />
              {doc.issues_list.length} citation flag{doc.issues_list.length === 1 ? "" : "s"}
            </h2>
            <ul className="mt-2 space-y-1 text-small text-ink-2">
              {flags.map((f) => (
                <li key={f.id}>{f.text}</li>
              ))}
            </ul>
          </section>
        ) : (
          <p className="text-small font-medium text-lagoon" role="status">
            Every problem and evidence statement
            {doc.stories.length > 0 && " and every user story"} cites a record from the evidence
            below.
          </p>
        )}

        {!editing && (
          <ApprovalPanel
            status={doc.status === "approved" ? "approved" : "draft"}
            last={doc.last_decision}
            decisions={doc.decisions}
            flags={flags}
            canDecide={canEdit && !doc.last_decision && doc.stories_status !== "writing"}
            hint={
              !canEdit
                ? undefined
                : doc.stories_status === "writing"
                  ? "You can decide once the user stories are saved."
                  : doc.status === "approved"
                    ? "Editing makes a new draft version. This approval stays in the history."
                    : doc.last_decision
                      ? "Edit the PRD to make a new version, which can then be approved."
                      : "Approving covers this version and its user stories."
            }
            decide={decide}
          />
        )}

        {editing ? (
          <Editor
            ws={ws}
            doc={doc}
            onDone={() => {
              setEditing(false);
            }}
          />
        ) : (
          <>
            {doc.sections.map((s) => (
              <section key={s.key} aria-labelledby={`s-${s.key}`} className="space-y-3">
                <h2 id={`s-${s.key}`} className="text-section font-semibold">
                  {s.title}
                </h2>
                <SectionBody markdown={s.markdown} inline={inline} />
              </section>
            ))}
            <StoriesSection
              ws={ws}
              doc={doc}
              canEdit={canEdit && doc.status === "draft"}
              statement={inline}
            />
          </>
        )}

        <section aria-labelledby="evidence-heading" className="space-y-3">
          <h2 id="evidence-heading" className="text-section font-semibold">
            Evidence records
          </h2>
          <p className="text-small text-ink-3">
            The records the model was given, as it saw them (personal data masked).
          </p>
          {doc.evidence.map((e) => {
            const recordId = e.record_id;
            if (e.deleted || recordId === null) return <DeletedQuote key={e.code} label={e.code} />;
            return (
              <PullQuote
                key={e.code}
                compact
                clamp
                text={e.text}
                caption={
                  <>
                    <span className="font-semibold text-ink-2">{e.code}</span> ·{" "}
                    {sourceNoun[e.source_type] ?? "Customer feedback"}
                    {e.occurred_at && <> · {formatDay(e.occurred_at)}</>}
                  </>
                }
                action={
                  <button
                    type="button"
                    className="rounded font-medium text-lagoon underline-offset-4 hover:underline"
                    onClick={() => {
                      setOpenRecord(recordId);
                    }}
                  >
                    Open record E-{recordId.slice(0, 6)}
                  </button>
                }
              />
            );
          })}
        </section>
      </article>
    </>
  );
}

/** One PRD: writing state, the failed state, or the draft to read, edit and export. */
export function PrdPage() {
  const { docId = "" } = useParams();
  const { active } = useActiveWorkspace();
  const ws = active?.workspace_id ?? "";
  const doc = useDocument(ws, docId);
  const back = (
    <Link
      to="/prds"
      className="mb-6 inline-flex items-center gap-1 text-small text-ink-2 hover:text-ink"
    >
      <ArrowLeft className="size-4" aria-hidden /> All PRDs
    </Link>
  );
  if (doc.isPending) {
    return (
      <>
        {back}
        <Skeleton className="h-96 w-full rounded-xl" aria-label="Loading the PRD" />
      </>
    );
  }
  if (doc.isError) {
    return (
      <>
        {back}
        <ErrorAlert
          error={doc.error}
          title="The PRD could not load"
          onRetry={() => void doc.refetch()}
        />
      </>
    );
  }
  const d = doc.data;
  return (
    <div className="max-w-4xl">
      {back}
      {d.status === "generating" ? (
        <div className="space-y-4 rounded-xl border bg-card p-6" role="status">
          <h1 className="text-title font-semibold">Writing the PRD for “{d.source_title}”</h1>
          <p className="text-body text-ink-2">
            The local model is drafting it from the evidence. This usually takes under a minute; the
            page updates by itself.
          </p>
          <Skeleton className="h-4 w-3/4" />
          <Skeleton className="h-4 w-2/3" />
          <Skeleton className="h-4 w-1/2" />
        </div>
      ) : d.status === "generation_failed" ? (
        <div className="rounded-xl border bg-card">
          <EmptyState
            title="This PRD was not written"
            description="None of the model's drafts passed the checks against your data, so none was saved. Try again from Priorities; a new analysis can also help."
            action={
              <Button asChild>
                <Link to="/priorities">Open Priorities</Link>
              </Button>
            }
          />
        </div>
      ) : (
        <Reader ws={ws} doc={d} />
      )}
    </div>
  );
}
