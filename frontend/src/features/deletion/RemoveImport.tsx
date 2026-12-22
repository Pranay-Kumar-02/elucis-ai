import { Trash2 } from "lucide-react";
import { useId, useState } from "react";

import { Panel, PanelHeader } from "@/components/layout/Panel";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { DeletionConfirm } from "@/features/deletion/DeletionImpact";
import { useImportImpact, useRemoveImport } from "@/features/deletion/queries";

const count = (n: number, one: string, many: string) =>
  `${n.toLocaleString()} ${n === 1 ? one : many}`;

/** Owners only (API-19, IMP-89): remove an import, its records and its file. */
export function RemoveImport({ ws, importId }: { ws: string; importId: string }) {
  const [confirming, setConfirming] = useState(false);
  const [typed, setTyped] = useState("");
  const inputId = useId();
  const impact = useImportImpact(ws, importId, confirming);
  const remove = useRemoveImport(ws, importId);
  const extra: string[] = [];
  if (impact.data) {
    if (impact.data.metric_observations > 0)
      extra.push(
        `${count(impact.data.metric_observations, "usage metric value", "usage metric values")} deleted`,
      );
  }
  return (
    <Panel aria-labelledby="remove-import-heading">
      <PanelHeader
        id="remove-import-heading"
        title="Remove this import"
        description="Permanently deletes the import, its records and its uploaded file, everywhere they were used. PRDs, reports and Assistant answers that cited them stay, with each citation marked as deleted. The audit log keeps only who removed it and when, never the text."
      />
      <div className="px-6 py-4">
        {confirming ? (
          <DeletionConfirm
            title="Remove this import?"
            impact={impact}
            extra={extra}
            error={remove.error}
            pending={remove.isPending}
            confirmLabel="Remove import permanently"
            ready={typed === impact.data?.name}
            onConfirm={() => {
              remove.mutate(typed);
            }}
            onCancel={() => {
              setConfirming(false);
              setTyped("");
              remove.reset();
            }}
          >
            {impact.data && (
              <div className="space-y-1.5">
                <Label htmlFor={inputId}>
                  Type <span className="font-semibold break-all">{impact.data.name}</span> to
                  confirm
                </Label>
                <Input
                  id={inputId}
                  autoComplete="off"
                  value={typed}
                  onChange={(e) => {
                    setTyped(e.target.value);
                  }}
                />
              </div>
            )}
          </DeletionConfirm>
        ) : (
          <Button
            variant="outline"
            className="text-destructive hover:text-destructive"
            onClick={() => {
              setConfirming(true);
            }}
          >
            <Trash2 aria-hidden />
            Remove import…
          </Button>
        )}
      </div>
    </Panel>
  );
}
