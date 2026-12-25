import { Info } from "lucide-react";
import { useId } from "react";

import { Panel, PanelHeader } from "@/components/layout/Panel";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { NativeSelect } from "@/components/ui/native-select";
import { fieldLabels, fieldsFor } from "@/features/sources/fields";
import type { ColumnMapping, FilePreviewOut, MappingField } from "@/lib/api/types";

interface Props {
  preview: FilePreviewOut;
  mapping: ColumnMapping;
  onChange: (mapping: ColumnMapping) => void;
  onCheck: () => void;
  checking: boolean;
}

function firstValue(preview: FilePreviewOut, column: string | undefined): string | null {
  if (!column) return null;
  const index = preview.columns.indexOf(column);
  const value = preview.preview_rows.map((row) => row[index] ?? "").find((v) => v.trim() !== "");
  return value ?? null;
}

/** Step 3 (UI-03): match file columns to standard fields. Suggestions are only proposals. */
export function MappingForm({ preview, mapping, onChange, onCheck, checking }: Props) {
  const baseId = useId();
  const fields = fieldsFor(preview.source_type);
  const required = new Set<MappingField>(preview.required_fields);
  const missing = preview.required_fields.filter((f) => !mapping[f]);
  const isFeedback = preview.source_type !== "metrics";
  const fixedLayout = preview.detected_format === "txt";

  const setField = (field: MappingField, column: string) => {
    const next: ColumnMapping = Object.fromEntries(
      Object.entries(mapping).filter(([key]) => key !== field),
    );
    if (column) next[field] = column;
    onChange(next);
  };

  const renderField = (field: MappingField) => {
    const id = `${baseId}-${field}`;
    const sample = firstValue(preview, mapping[field]);
    return (
      <div key={field}>
        <label htmlFor={id} className="mb-1.5 block text-small font-medium">
          {fieldLabels[field]}
          {required.has(field) && (
            <span className="text-destructive" aria-hidden>
              {" "}
              *
            </span>
          )}
        </label>
        <NativeSelect
          id={id}
          value={mapping[field] ?? ""}
          aria-required={required.has(field)}
          aria-invalid={required.has(field) && !mapping[field]}
          onChange={(e) => {
            setField(field, e.target.value);
          }}
        >
          <option value="">Not in this file</option>
          {preview.columns.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </NativeSelect>
        <p
          className="mt-1 h-4 truncate text-caption text-muted-foreground"
          title={sample ?? undefined}
        >
          {sample ? `e.g. ${sample}` : ""}
        </p>
      </div>
    );
  };
  const requiredFields = fields.filter((f) => required.has(f));
  const optionalFields = fields.filter((f) => !required.has(f));

  return (
    <Panel aria-labelledby="mapping-heading">
      <PanelHeader
        id="mapping-heading"
        title="Match columns"
        description={
          fixedLayout
            ? "Text is split automatically; nothing to match."
            : "Suggested from the column names. Check each one before continuing."
        }
      />
      {!fixedLayout && (
        <div className="space-y-6 px-6 py-5">
          <fieldset>
            <legend className="mb-3 text-caption font-medium text-muted-foreground">
              Required
            </legend>
            <div className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
              {requiredFields.map(renderField)}
            </div>
          </fieldset>
          <fieldset>
            <legend className="mb-3 text-caption font-medium text-muted-foreground">
              Optional: add what the file has
            </legend>
            <div className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
              {optionalFields.map(renderField)}
            </div>
          </fieldset>
        </div>
      )}
      {isFeedback && !mapping.customer_id && (
        <div className="px-6 pb-5">
          <Alert>
            <Info aria-hidden />
            <AlertDescription>
              Without a customer ID column, customer identity will be unknown. Reach and claims
              about how many customers want something will be limited.
            </AlertDescription>
          </Alert>
        </div>
      )}
      <div className="flex flex-wrap items-center justify-end gap-3 rounded-b-xl border-t bg-background px-6 py-3">
        {missing.length > 0 && (
          <span className="mr-auto text-small text-muted-foreground">
            Choose a column for {missing.map((f) => fieldLabels[f]).join(", ")} to continue.
          </span>
        )}
        <Button onClick={onCheck} disabled={checking || missing.length > 0}>
          {checking ? "Checking records…" : "Check records"}
        </Button>
      </div>
    </Panel>
  );
}
