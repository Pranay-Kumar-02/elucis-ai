import { useId, useState, type ReactNode, type SubmitEvent } from "react";
import { Link, useSearchParams } from "react-router";

import { PullQuote } from "@/components/evidence/PullQuote";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Panel, PanelBody, PanelHeader } from "@/components/layout/Panel";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { categoryLabels } from "@/features/analysis/queries";
import { piiLabels } from "@/features/imports/labels";
import { useLineage } from "@/features/observability/queries";
import { ApiError } from "@/lib/api/client";
import type { LineageOut } from "@/lib/api/types";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const methods: Record<string, string> = {
  llm: "the local model",
  classifier: "the fast classifier",
  human: "a person",
};

function Step({ title, children }: { title: string; children: ReactNode }) {
  return (
    <li className="relative border-l-2 border-hairline pb-5 pl-5 last:pb-0">
      <span
        aria-hidden
        className="absolute top-1 -left-[7px] size-3 rounded-full border-2 border-accent bg-card"
      />
      <h3 className="font-semibold">{title}</h3>
      <div className="mt-1 space-y-1 text-small text-ink-2">{children}</div>
    </li>
  );
}

function Lineage({ data }: { data: LineageOut }) {
  const r = data.record;
  const masked = Object.entries(r.pii_counts).filter(([, n]) => n > 0);
  const models = data.labelled_by
    .map(
      (m) =>
        `${m.model_tag}${m.provider === "ollama" ? "" : ` on ${m.provider}`}, ${m.call_id}${m.prompt_version ? ` ${m.prompt_version}` : ""}`,
    )
    .join("; ");
  return (
    <ol aria-label="Record lineage" className="mt-2">
      <Step title="Imported">
        <p>
          {r.source_filename ?? "A file"}, row {r.row_number.toLocaleString()}
          {r.source_record_id && <> (source ID {r.source_record_id})</>}
          {data.import_created_at && (
            <>, {new Date(data.import_created_at).toLocaleString()}</>
          )}.{" "}
          <Link
            className="text-accent-text underline-offset-2 hover:underline"
            to={`/imports/${r.import_job_id}`}
          >
            Open the import report
          </Link>
        </p>
      </Step>
      <Step title="Cleaned and masked">
        <p>
          Preprocessing stage: {data.stage}.{" "}
          {masked.length > 0
            ? `Masked: ${masked.map(([k, n]) => `${(piiLabels[k] ?? k).toLowerCase()} (${n.toLocaleString()})`).join(", ")}.`
            : "No personal data found."}
          {r.duplicate_of && " Exact duplicate of another record."}
          {!r.analysable &&
            r.exclusion_reason &&
            ` Left out of the analysis: ${r.exclusion_reason}.`}
          {r.spam_status === "flagged" && ` Flagged: ${r.spam_reason ?? "spam rules"}.`}
        </p>
        {r.processed_text === null ? (
          <p>The text is not shown because its personal data could not be masked.</p>
        ) : (
          <PullQuote
            compact
            className="whitespace-pre-line"
            text={r.processed_text}
            caption="Masked text, as every model and page reads it"
          />
        )}
      </Step>
      <Step title="Labelled">
        {r.category ? (
          <p>
            {categoryLabels[r.category] ?? r.category}, {r.sentiment ?? "no sentiment"}
            {r.confidence !== null && `, confidence ${r.confidence.toFixed(2)}`}, by{" "}
            {methods[r.label_method ?? ""] ?? "the analysis"}
            {models && ` (${models})`}.
          </p>
        ) : (
          <p>
            {data.run_id ? "Not labelled in the current analysis." : "No analysis has run yet."}
          </p>
        )}
        {r.human_label && (
          <p>
            A person relabelled it{" "}
            {categoryLabels[r.human_label.category] ?? r.human_label.category},{" "}
            {r.human_label.sentiment} on the Review page.
          </p>
        )}
      </Step>
      <Step title="Grouped">
        {r.theme_id || r.request_id ? (
          <>
            {r.theme_id && (
              <p>
                Theme{" "}
                <Link
                  className="text-accent-text underline-offset-2 hover:underline"
                  to={`/themes?theme=${r.theme_id}`}
                >
                  {r.theme_name}
                </Link>
                {data.theme_source === "override" ? ", placed by a person" : ", by clustering"}
                {data.theme_probability !== null &&
                  ` (membership ${data.theme_probability.toFixed(2)})`}
                .
              </p>
            )}
            {r.request_id && (
              <p>
                Feature request{" "}
                <Link
                  className="text-accent-text underline-offset-2 hover:underline"
                  to={`/requests?group=${r.request_id}`}
                >
                  {r.request_title}
                </Link>
                .
              </p>
            )}
          </>
        ) : (
          <p>In no theme or feature request of the current analysis.</p>
        )}
        {data.run_finished_at && (
          <p className="text-ink-3">
            Current analysis finished {new Date(data.run_finished_at).toLocaleString()}.
          </p>
        )}
      </Step>
    </ol>
  );
}

/** Where one record came from and what the pipeline made of it (masked text only). */
export function LineagePanel({ ws }: { ws: string }) {
  const [params, setParams] = useSearchParams();
  const recordId = params.get("record");
  const valid = recordId !== null && UUID.test(recordId) ? recordId : null;
  const [draft, setDraft] = useState(recordId ?? "");
  const [invalid, setInvalid] = useState(false);
  const lineage = useLineage(ws, valid);
  const inputId = useId();
  const errorId = useId();

  const submit = (e: SubmitEvent<HTMLFormElement>) => {
    e.preventDefault();
    const id = draft.trim();
    setInvalid(!UUID.test(id));
    if (!UUID.test(id)) return;
    const next = new URLSearchParams(params);
    next.set("record", id);
    setParams(next, { replace: true });
  };

  return (
    <Panel aria-labelledby="obs-lineage">
      <PanelHeader
        id="obs-lineage"
        title="Record lineage"
        description="Follow one record from its file through masking and labelling to its theme or feature request. Use Trace on a record's panel, or paste its ID."
      />
      <PanelBody className="space-y-4">
        <form className="flex flex-wrap items-end gap-3" onSubmit={submit} noValidate>
          <div className="min-w-0 flex-1 basis-72 space-y-1.5">
            <Label htmlFor={inputId}>Record ID</Label>
            <Input
              id={inputId}
              className="h-9 font-mono"
              value={draft}
              aria-invalid={invalid || undefined}
              aria-describedby={invalid ? errorId : undefined}
              onChange={(e) => {
                setDraft(e.target.value);
              }}
            />
            {invalid && (
              <p id={errorId} className="text-small text-destructive">
                Enter a full record ID, like 3f2a9c1e-…-…
              </p>
            )}
          </div>
          <Button type="submit" size="sm" className="h-9">
            Trace
          </Button>
        </form>
        {lineage.isFetching && !lineage.data && (
          <Skeleton className="h-48 w-full" aria-label="Loading the lineage" />
        )}
        {lineage.isError &&
          (lineage.error instanceof ApiError && lineage.error.status === 404 ? (
            <p role="status" className="text-small">
              No record with this ID in this workspace.
            </p>
          ) : (
            <ErrorAlert
              error={lineage.error}
              title="The lineage could not load"
              onRetry={() => void lineage.refetch()}
            />
          ))}
        {lineage.data && <Lineage data={lineage.data} />}
      </PanelBody>
    </Panel>
  );
}
