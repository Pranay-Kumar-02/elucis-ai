import { ChevronsUpDown, Plus } from "lucide-react";
import { useId } from "react";
import { Link } from "react-router";

import { useActiveWorkspace } from "@/features/workspaces/active";
import { roleLabels } from "@/features/workspaces/roles";

/**
 * Sidebar control for FR-AUTH-10: choose the active workspace among the user's memberships.
 * A raised rail button shows the workspace and the user's role; a native select laid over
 * it does the choosing, so keyboard and screen-reader behaviour stay the platform's own.
 */
export function WorkspaceSwitcher() {
  const { active, memberships, select } = useActiveWorkspace();
  const id = useId();

  if (!active) {
    return (
      <Link
        to="/workspaces"
        className="flex items-center gap-3 rounded-lg border border-dashed border-rail-border px-3 py-2.5 text-small font-medium text-rail-text hover:bg-rail-raised"
      >
        <Plus className="size-4" aria-hidden />
        Create a workspace
      </Link>
    );
  }
  const letter = active.workspace_name.trim().charAt(0).toUpperCase() || "?";
  return (
    <>
      <div className="relative rounded-lg border border-rail-border bg-rail-raised transition-colors hover:border-rail-muted/60 has-[select:focus-visible]:outline-2 has-[select:focus-visible]:outline-offset-2 has-[select:focus-visible]:outline-ring">
        <div aria-hidden className="flex items-center gap-3 px-3 py-2.5">
          <span className="flex size-8 shrink-0 items-center justify-center rounded-md bg-signal text-body font-semibold text-rail">
            {letter}
          </span>
          <span className="min-w-0 flex-1 leading-tight">
            <span className="block truncate text-small font-medium text-white">
              {active.workspace_name}
            </span>
            <span className="text-caption text-rail-muted">{roleLabels[active.role]}</span>
          </span>
          <ChevronsUpDown className="size-4 shrink-0 text-rail-muted" />
        </div>
        <label htmlFor={id} className="sr-only">
          Active workspace
        </label>
        <select
          id={id}
          className="absolute inset-0 size-full cursor-pointer appearance-none opacity-0"
          value={active.workspace_id}
          onChange={(e) => {
            select(e.target.value);
          }}
        >
          {memberships.map((m) => (
            <option key={m.workspace_id} value={m.workspace_id}>
              {m.workspace_name}
            </option>
          ))}
        </select>
      </div>
      <Link
        to="/workspaces"
        className="mt-1 inline-block rounded px-3 py-1 text-small text-rail-text hover:text-white"
      >
        All workspaces
      </Link>
    </>
  );
}
