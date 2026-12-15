import { FileText, ListChecks } from "lucide-react";
import { useNavigate } from "react-router";

import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Button } from "@/components/ui/button";
import { useStartPrd } from "@/features/documents/queries";
import { useActiveWorkspace } from "@/features/workspaces/active";
import type { PriorityKind } from "@/lib/api/types";

/** Starts a PRD draft for a pain point or request group and opens it; with ``stories``, the
 * job writes its user stories next (IMP-71). Editors only. */
export function GeneratePrdButton({
  kind,
  id,
  size = "sm",
  stories = false,
}: {
  kind: PriorityKind;
  id: string;
  size?: "sm" | "default";
  stories?: boolean;
}) {
  const { active } = useActiveWorkspace();
  const navigate = useNavigate();
  const start = useStartPrd(active?.workspace_id ?? "");
  if (!active || active.role === "viewer") return null;
  return (
    <div className="space-y-2">
      <Button
        size={size}
        variant="outline"
        disabled={start.isPending}
        onClick={() => {
          start.mutate(
            { kind, id, stories },
            {
              onSuccess: (ref) => {
                void navigate(`/prds/${ref.resource_id}`);
              },
            },
          );
        }}
      >
        {stories ? <ListChecks aria-hidden /> : <FileText aria-hidden />}
        {start.isPending ? "Starting…" : stories ? "PRD with user stories" : "Generate PRD"}
      </Button>
      {start.isError && <ErrorAlert error={start.error} title="The PRD could not be started" />}
    </div>
  );
}
