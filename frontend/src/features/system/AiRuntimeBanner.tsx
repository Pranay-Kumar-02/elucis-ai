import { Sparkles, WifiOff } from "lucide-react";
import { useEffect } from "react";
import { Link } from "react-router";

import { useHealth } from "@/features/system/queries";
import { aiPausedReason } from "@/features/system/status";

/** The last health check failed: what is on the page may be out of date. */
function ConnectionBanner() {
  return (
    <div
      role="status"
      className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-destructive/25 bg-destructive/10 px-4 py-2 text-small md:px-8"
    >
      <WifiOff className="size-4 text-destructive" aria-hidden />
      <span>
        <strong className="font-medium">The server can’t be reached.</strong> This page may be out
        of date. It updates by itself when the connection is back.
      </span>
    </div>
  );
}

/** D12 §2: when the AI runtime is unavailable, say so once and keep the rest usable. */
export function AiRuntimeBanner() {
  const { data, isError, refetch } = useHealth();
  // Check at once when the browser loses its connection, not at the next 30 s poll.
  useEffect(() => {
    const check = () => void refetch();
    window.addEventListener("offline", check);
    return () => {
      window.removeEventListener("offline", check);
    };
  }, [refetch]);
  if (isError) return <ConnectionBanner />;
  const reason = aiPausedReason(data?.checks["model_runtime"]);
  if (!reason) return null;
  return (
    <div
      role="status"
      className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-warning/25 bg-warning/10 px-4 py-2 text-small md:px-8"
    >
      <Sparkles className="size-4 text-warning" aria-hidden />
      <span>
        <strong className="font-medium">AI features are paused.</strong> {reason} Everything else
        works.
      </span>
      <Link
        to="/settings/system"
        className="font-medium text-accent-text underline-offset-4 hover:underline"
      >
        View details
      </Link>
    </div>
  );
}
