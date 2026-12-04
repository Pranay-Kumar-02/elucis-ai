import { Plus, X } from "lucide-react";
import { useId, useState, type SubmitEvent } from "react";

import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useUpdateWorkspace } from "@/features/workspaces/queries";
import type { WorkspaceOut } from "@/lib/api/types";

const MAX_NAMES = 50;
const MAX_LENGTH = 80;

/**
 * Names never masked (F-14, IMP-53). Masking replaces personal names with [NAME], and the
 * name model often takes a product's own name for one. An Owner lists the words to keep;
 * each change is saved and audited at once. Only whole, case-insensitive matches of a
 * detected name are kept; e-mail addresses and numbers are always masked.
 */
export function MaskAllowlistCard({ workspace }: { workspace: WorkspaceOut }) {
  const update = useUpdateWorkspace(workspace.id);
  const inputId = useId();
  const [draft, setDraft] = useState("");
  const isOwner = workspace.role === "owner";
  const names = workspace.mask_allowlist;
  const has = (name: string) => names.some((n) => n.toLowerCase() === name.toLowerCase());
  const product = workspace.product_name?.trim();
  const value = draft.trim();
  const problem = !value
    ? null
    : has(value)
      ? "Already in the list."
      : value.length > MAX_LENGTH
        ? `At most ${String(MAX_LENGTH)} characters.`
        : names.length >= MAX_NAMES
          ? `At most ${String(MAX_NAMES)} names.`
          : null;

  const save = (next: string[], after?: () => void) => {
    update.mutate(
      { mask_allowlist: next },
      {
        onSuccess: () => {
          after?.();
        },
      },
    );
  };
  const add = (e: SubmitEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!value || problem) return;
    save([...names, value], () => {
      setDraft("");
    });
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Names never masked</CardTitle>
        <CardDescription>
          Imports replace personal names with [NAME]. Add your product's name, or other words the
          masking mistakes for a person's name, to keep them readable. Only a whole name matches, in
          any capitals; e-mail addresses and numbers are always masked.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {update.isError && <ErrorAlert error={update.error} title="The list was not saved" />}
        {names.length === 0 ? (
          <p className="text-small text-muted-foreground">No names yet: every name is masked.</p>
        ) : (
          <ul className="flex flex-wrap gap-2" aria-label="Names never masked">
            {names.map((name) => (
              <li
                key={name}
                className="inline-flex items-center gap-1 rounded-full border bg-card py-0.5 pr-1 pl-3 text-small"
              >
                {name}
                {isOwner && (
                  <Button
                    type="button"
                    size="icon"
                    variant="ghost"
                    className="size-6"
                    aria-label={`Remove ${name}`}
                    disabled={update.isPending}
                    onClick={() => {
                      save(names.filter((n) => n !== name));
                    }}
                  >
                    <X aria-hidden />
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
        {isOwner ? (
          <form className="space-y-2" onSubmit={add} noValidate>
            <Label htmlFor={inputId}>Add a name</Label>
            <div className="flex flex-wrap items-center gap-2">
              <Input
                id={inputId}
                className="max-w-xs"
                value={draft}
                aria-invalid={problem ? true : undefined}
                aria-describedby={problem ? `${inputId}-problem` : undefined}
                onChange={(e) => {
                  setDraft(e.target.value);
                }}
              />
              <Button
                type="submit"
                variant="outline"
                disabled={!value || !!problem || update.isPending}
              >
                <Plus aria-hidden /> Add
              </Button>
              {product && !has(product) && (
                <Button
                  type="button"
                  variant="ghost"
                  disabled={update.isPending || names.length >= MAX_NAMES}
                  onClick={() => {
                    save([...names, product]);
                  }}
                >
                  Add “{product}”
                </Button>
              )}
            </div>
            {problem && (
              <p id={`${inputId}-problem`} className="text-small text-destructive">
                {problem}
              </p>
            )}
          </form>
        ) : (
          <p className="text-small text-muted-foreground">Only Owners can edit this list.</p>
        )}
        <p className="text-small text-muted-foreground">
          A change applies to imports started after it. Records already imported keep their masking.
        </p>
      </CardContent>
    </Card>
  );
}
