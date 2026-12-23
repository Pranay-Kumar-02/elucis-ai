import { Trash2 } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { DeletionConfirm } from "@/features/deletion/DeletionImpact";
import { useDeleteRecord, useRecordImpact } from "@/features/deletion/queries";

/** Owners only (IMP-89): delete one record after seeing what it affects. */
export function DeleteRecord({
  ws,
  recordId,
  onDeleted,
}: {
  ws: string;
  recordId: string;
  onDeleted: () => void;
}) {
  const [confirming, setConfirming] = useState(false);
  const impact = useRecordImpact(ws, recordId, confirming);
  const remove = useDeleteRecord(ws);

  if (!confirming)
    return (
      <Button
        variant="ghost"
        size="sm"
        className="text-destructive hover:bg-destructive/10 hover:text-destructive"
        onClick={() => {
          setConfirming(true);
        }}
      >
        <Trash2 aria-hidden />
        Delete this record
      </Button>
    );
  return (
    <DeletionConfirm
      title="Permanently delete this record?"
      impact={impact}
      error={remove.error}
      pending={remove.isPending}
      confirmLabel="Delete permanently"
      onConfirm={() => {
        remove.mutate(recordId, { onSuccess: onDeleted });
      }}
      onCancel={() => {
        setConfirming(false);
        remove.reset();
      }}
    />
  );
}
