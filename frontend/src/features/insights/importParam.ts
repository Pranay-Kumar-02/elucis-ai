import { useSearchParams } from "react-router";

import { formatDay } from "@/features/imports/labels";
import type { ImportScopeOut } from "@/lib/api/types";

/** The import a page is limited to, kept in `?import=<id>` so links and reloads keep it. */
export function useImportParam(): [string | undefined, (id: string | undefined) => void] {
  const [params, setParams] = useSearchParams();
  const current = params.get("import") ?? undefined;
  const set = (id: string | undefined) => {
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (id) next.set("import", id);
        else next.delete("import");
        return next;
      },
      { replace: true },
    );
  };
  return [current, set];
}

export function importName(scope: Pick<ImportScopeOut, "original_filename" | "created_at">) {
  return `${scope.original_filename ?? "Pasted data"} · ${formatDay(scope.created_at)}`;
}
