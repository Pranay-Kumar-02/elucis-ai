import { useId } from "react";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { NativeSelect } from "@/components/ui/native-select";
import { importName } from "@/features/insights/importParam";
import { useImportScopes } from "@/features/insights/queries";
import type { ImportScopeOut } from "@/lib/api/types";

function optionLabel(scope: ImportScopeOut) {
  const n = scope.records;
  const count =
    n === 0 ? "not in the latest analysis" : `${n.toLocaleString()} record${n === 1 ? "" : "s"}`;
  return `${importName(scope)} · ${count}`;
}

/**
 * The import select used by Insights, Requests and Priorities (IMP-83). Hidden when the
 * workspace has a single import, since "all imports" and "this import" are then the same.
 */
export function ImportScopeSelect({
  ws,
  value,
  onChange,
  className,
}: {
  ws: string;
  value: string | undefined;
  onChange: (id: string | undefined) => void;
  className?: string;
}) {
  const id = useId();
  const scopes = useImportScopes(ws);
  const list = scopes.data ?? [];
  // A linked import stays selectable even before the list arrives or if it is not in it.
  if (list.length < 2 && !value) return null;
  return (
    <div className={className ?? "flex items-center gap-2"}>
      <label htmlFor={id} className="text-small text-ink-2">
        Import
      </label>
      <NativeSelect
        id={id}
        className="h-9 w-auto max-w-full"
        value={value ?? ""}
        onChange={(e) => {
          onChange(e.target.value || undefined);
        }}
      >
        <option value="">All imports</option>
        {list.map((s) => (
          <option key={s.id} value={s.id}>
            {optionLabel(s)}
          </option>
        ))}
        {value && !list.some((s) => s.id === value) && (
          <option value={value}>{scopes.isPending ? "Loading import…" : "Unknown import"}</option>
        )}
      </NativeSelect>
    </div>
  );
}

/** A plain statement of the scope, with a way back to every import. */
export function ImportScopeNote({
  ws,
  importId,
  onClear,
  what,
}: {
  ws: string;
  importId: string;
  onClear: () => void;
  /** What the page shows, e.g. "Ranked on", "Showing". */
  what: string;
}) {
  const scopes = useImportScopes(ws);
  const scope = scopes.data?.find((s) => s.id === importId);
  return (
    <div
      role="status"
      className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-accent/30 bg-accent/5 px-4 py-2 text-small text-ink-2"
    >
      <span>
        {what} records from{" "}
        {scope ? (
          <Link to={`/imports/${scope.id}`} className="font-medium text-ink underline">
            {importName(scope)}
          </Link>
        ) : (
          "one import"
        )}{" "}
        only.
        {scope?.records === 0 && " This import is not in the latest analysis yet: run it again."}
      </span>
      <Button variant="ghost" size="sm" className="font-medium text-accent-text" onClick={onClear}>
        Show all imports
      </Button>
    </div>
  );
}
