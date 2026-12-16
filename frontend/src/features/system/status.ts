import type { CheckOut, CheckStatus, HealthOut } from "@/lib/api/types";

export type Tone = "success" | "warning" | "destructive" | "secondary";

export const checkLabel: Record<CheckStatus, { label: string; tone: Tone }> = {
  ok: { label: "Operational", tone: "success" },
  unavailable: { label: "Unavailable", tone: "destructive" },
  not_configured: { label: "Not set up", tone: "secondary" },
};

export const checkNames: Record<string, string> = {
  database: "Database",
  model_runtime: "AI runtime",
  worker: "Background processing",
};

/** One plain-language summary of service health for the shell and dashboard. */
export function serviceSummary(
  health: HealthOut | undefined,
  failed: boolean,
): { label: string; tone: Tone } {
  if (failed) return { label: "Server not reachable", tone: "destructive" };
  if (!health) return { label: "Checking services", tone: "secondary" };
  if (health.checks["database"]?.status !== "ok")
    return { label: "Database not connected", tone: "destructive" };
  if (health.checks["model_runtime"]?.status !== "ok")
    return { label: "AI features paused", tone: "warning" };
  if (health.checks["worker"]?.status === "unavailable")
    return { label: "Background processing stopped", tone: "warning" };
  return { label: "All systems operational", tone: "success" };
}

/** What the background worker is doing, from its heartbeat check, in user terms. */
export function workerMessage(check: CheckOut | undefined): string {
  if (!check) return "Checking background processing.";
  if (check.status === "ok")
    return check.detail === "processing jobs"
      ? "Processing jobs now."
      : "Ready. Imports and analysis runs start as soon as you submit them.";
  if (check.status === "not_configured")
    return "Starts working once the database is connected and its tables are created.";
  if (check.detail?.startsWith("a running job"))
    return "A running job stopped responding. Restart the worker; it picks the job up again from its last checkpoint.";
  if (check.detail?.startsWith("no worker"))
    return "The background worker isn't running. Start it to run imports, analyses and document generation.";
  if (check.detail?.startsWith("jobs are waiting"))
    return "Imports or analysis runs are waiting, but no worker is picking them up. Start the worker to continue.";
  return "Background processing can't be checked because the database isn't reachable.";
}

/** Why AI features are paused, in user terms, or null when they are available. */
export function aiPausedReason(check: CheckOut | undefined): string | null {
  if (!check || check.status === "ok") return null;
  const missing = check.detail?.match(/model not pulled: (.+)$/)?.[1];
  if (missing) return `The ${missing} model isn't installed on this machine yet.`;
  return "The local AI runtime isn't running.";
}
