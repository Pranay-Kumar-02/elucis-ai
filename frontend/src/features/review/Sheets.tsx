import { Upload } from "lucide-react";
import { useRef } from "react";

import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { categoryLabels } from "@/features/analysis/queries";
import { useAgreement, useImportSheet } from "@/features/review/queries";
import type { HumanLabelOut } from "@/lib/api/types";

/** The fields two labellers are compared on, in the sheet's words (IMP-60). */
const fieldLabels: Record<string, string> = {
  is_issue: "An issue",
  category: "Category",
  is_request: "A feature request",
  theme_group: "Theme group",
  request_group: "Request group",
};

function value(label: HumanLabelOut, field: string): string {
  const raw = label[field as keyof HumanLabelOut];
  if (raw === null || raw === "") return "Not answered";
  if (typeof raw === "boolean") return raw ? "Yes" : "No";
  const text = String(raw);
  return field === "category" ? (categoryLabels[text] ?? text) : text;
}

/** Import completed labelling sheets and see how far the labellers agree. */
export function LabellingSheets({ ws, canEdit }: { ws: string; canEdit: boolean }) {
  const input = useRef<HTMLInputElement>(null);
  const importing = useImportSheet(ws);
  const agreement = useAgreement(ws);
  const compared = agreement.data && agreement.data.records > 0 ? agreement.data : null;
  if (!canEdit && !compared) return null;
  const report = importing.data;
  return (
    <section
      aria-labelledby="sheets-heading"
      className="mb-4 space-y-3 rounded-xl border bg-card p-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-prose space-y-1">
          <h2 id="sheets-heading" className="text-small font-semibold">
            Labelling sheets
          </h2>
          <p className="text-small text-ink-3">
            Completed sheets in the labelling guide&apos;s format become people&apos;s labels, kept
            apart from the model&apos;s. Each is tagged with its sheet ID (sheet-1, sheet-2, …),
            never a name. Where two sheets disagree, the record waits here for a third person.
          </p>
        </div>
        {canEdit && (
          <>
            <input
              ref={input}
              type="file"
              accept=".csv,text/csv"
              className="sr-only"
              aria-label="Labelling sheet file"
              tabIndex={-1}
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) importing.mutate(file);
                e.target.value = "";
              }}
            />
            <Button
              variant="outline"
              size="sm"
              disabled={importing.isPending}
              onClick={() => input.current?.click()}
            >
              <Upload aria-hidden />
              {importing.isPending ? "Importing…" : "Import labelling sheet"}
            </Button>
          </>
        )}
      </div>

      {importing.isError && (
        <ErrorAlert error={importing.error} title="The sheet was not imported" />
      )}
      {report && (
        <Alert variant={report.rejected.length ? "attention" : "default"}>
          <AlertTitle>
            {report.sheet_id}: {report.imported.toLocaleString()} imported
          </AlertTitle>
          <AlertDescription>
            <p>
              {report.rows.toLocaleString()} rows: {report.imported.toLocaleString()} saved as new
              labels, {report.unchanged.toLocaleString()} unchanged, {report.empty.toLocaleString()}{" "}
              left empty, {report.rejected.length.toLocaleString()} rejected.
            </p>
            {report.rejected.length > 0 && (
              <table className="mt-2 w-full text-left text-small">
                <caption className="sr-only">Rejected rows</caption>
                <thead className="text-ink-3">
                  <tr>
                    <th className="pr-3 font-medium">Row</th>
                    <th className="pr-3 font-medium">record_id</th>
                    <th className="font-medium">Why</th>
                  </tr>
                </thead>
                <tbody>
                  {report.rejected.map((r) => (
                    <tr key={r.row} className="align-top">
                      <td className="pr-3 tabular-nums">{r.row}</td>
                      <td className="pr-3 font-mono">{r.record_id || "–"}</td>
                      <td>{r.reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </AlertDescription>
        </Alert>
      )}

      {compared && (
        <div>
          <p className="text-small text-ink-2">
            Agreement between labellers: {compared.records.toLocaleString()} records labelled in two
            sheets ({compared.sheets.join(", ")}).
          </p>
          <table className="mt-2 text-left text-small">
            <caption className="sr-only">Cohen&apos;s kappa per field</caption>
            <thead className="text-ink-3">
              <tr>
                <th className="pr-6 font-medium">Field</th>
                <th className="pr-6 font-medium">Both answered</th>
                <th className="pr-6 font-medium">Agreed</th>
                <th className="font-medium">Cohen&apos;s kappa</th>
              </tr>
            </thead>
            <tbody className="tabular-nums">
              {compared.fields.map((f) => (
                <tr key={f.field}>
                  <td className="pr-6">{fieldLabels[f.field] ?? f.field}</td>
                  <td className="pr-6">{f.pairs.toLocaleString()}</td>
                  <td className="pr-6">{f.agreed.toLocaleString()}</td>
                  <td>{f.kappa === null ? "No pairs" : f.kappa.toFixed(2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** Two sheets disagree on this record: each sheet's answer, side by side. */
export function ConflictNotice({
  labels,
  fields,
  canEdit,
}: {
  labels: HumanLabelOut[];
  fields: string[];
  canEdit: boolean;
}) {
  return (
    <Alert variant="attention">
      <AlertTitle>The labellers disagree</AlertTitle>
      <AlertDescription>
        <table className="mt-1 text-left text-small">
          <caption className="sr-only">Each sheet&apos;s answer</caption>
          <thead className="text-ink-3">
            <tr>
              <th className="pr-6 font-medium">Field</th>
              {labels.map((l) => (
                <th key={l.sheet_id} className="pr-6 font-medium">
                  {l.sheet_id}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {fields.map((field) => (
              <tr key={field}>
                <td className="pr-6">{fieldLabels[field] ?? field}</td>
                {labels.map((l) => (
                  <td key={l.sheet_id} className="pr-6">
                    {value(l, field)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-2">
          {canEdit
            ? "Save your labels below to settle it; both sheets' answers stay in the history."
            : "An Owner or Editor settles it by saving their labels here."}
        </p>
      </AlertDescription>
    </Alert>
  );
}
