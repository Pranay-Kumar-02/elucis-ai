import { MessageSquare } from "lucide-react";
import { lazy, Suspense, useState } from "react";
import { useLocation } from "react-router";

import { product } from "@/config/product";
import { useActiveWorkspace } from "@/features/workspaces/active";

// Loaded on first open, so the button costs every page almost nothing.
const AssistantPanel = lazy(() =>
  import("@/features/assistant/AssistantPanel").then((m) => ({ default: m.AssistantPanel })),
);

/**
 * The Assistant on every page (IMP-81): the "Ask" button at the bottom right that opens the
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
        aria-haspopup="dialog"
        aria-expanded={open}
        className="fixed right-5 bottom-5 z-30 flex h-13 items-center gap-2.5 rounded-full bg-marigold pr-5 pl-4 text-body font-semibold text-marigold-ink shadow-[0_14px_40px_rgb(227_165_26/0.22),0_4px_12px_rgb(0_0_0/0.35)] transition-colors hover:bg-marigold-hover md:right-8 md:bottom-8 print:hidden"
        onClick={() => {
          setLoaded(true);
          setOpen(true);
        }}
      >
        <MessageSquare className="size-5" aria-hidden />
        Ask {product.shortName}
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
