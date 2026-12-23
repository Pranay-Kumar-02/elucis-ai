import { MessagesSquare } from "lucide-react";
import { lazy, Suspense, useState } from "react";
import { useLocation } from "react-router";

import { useActiveWorkspace } from "@/features/workspaces/active";

// Loaded on first open, so the button costs every page almost nothing.
const AssistantPanel = lazy(() =>
  import("@/features/assistant/AssistantPanel").then((m) => ({ default: m.AssistantPanel })),
);

/**
 * The Assistant on every page (IMP-81): a button at the bottom right that opens the
 * Assistant in a side panel, with the same conversations, checks and citations as the
 * Assistant page. Hidden on the Assistant page itself and without a workspace.
 */
export function AssistantDock() {
  const { active } = useActiveWorkspace();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const [loaded, setLoaded] = useState(false);
  if (!active || pathname.startsWith("/assistant")) return null;
  return (
    <>
      <button
        type="button"
        aria-label="Open the Assistant"
        aria-haspopup="dialog"
        aria-expanded={open}
        className="fixed right-5 bottom-5 z-30 flex size-14 items-center justify-center rounded-full bg-primary text-primary-foreground shadow-lg transition-transform hover:scale-105 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring motion-reduce:transition-none md:right-8 md:bottom-8 print:hidden"
        onClick={() => {
          setLoaded(true);
          setOpen(true);
        }}
      >
        <MessagesSquare className="size-6" aria-hidden />
      </button>
      {loaded && (
        <Suspense fallback={null}>
          <AssistantPanel
            ws={active.workspace_id}
            open={open}
            onClose={() => {
              setOpen(false);
            }}
          />
        </Suspense>
      )}
    </>
  );
}
