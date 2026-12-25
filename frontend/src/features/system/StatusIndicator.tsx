import { Link } from "react-router";

import { useHealth } from "@/features/system/queries";
import { serviceSummary, type Tone } from "@/features/system/status";
import { cn } from "@/lib/utils";

const dot: Record<Tone, string> = {
  success: "bg-success",
  warning: "bg-warning",
  destructive: "bg-destructive",
  secondary: "bg-ink-3",
};

/** Live service summary in the sidebar (polls GET /api/v1/health); opens System status. */
export function StatusIndicator({ className }: { className?: string }) {
  const { data, isError } = useHealth();
  const state = serviceSummary(data, isError);
  return (
    <Link
      to="/settings/system"
      aria-live="polite"
      className={cn(
        "flex items-center gap-2.5 rounded-md px-3 py-2 text-small text-ink-2 transition-colors hover:bg-hover hover:text-ink-2",
        className,
      )}
    >
      <span className={cn("size-2 shrink-0 rounded-full", dot[state.tone])} aria-hidden />
      {state.label}
    </Link>
  );
}
