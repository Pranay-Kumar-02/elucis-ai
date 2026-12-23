import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api/endpoints";
import type { RunOut } from "@/lib/api/types";

export const analysisKeys = {
  status: (ws: string) => ["analysis", ws, "status"] as const,
};

export const isActive = (run: RunOut | null | undefined) =>
  run?.status === "queued" || run?.status === "running";

export function useAnalysisStatus(ws: string | undefined) {
  return useQuery({
    queryKey: analysisKeys.status(ws ?? "none"),
    queryFn: ({ signal }) => api.analysisStatus(ws ?? "", signal),
    enabled: Boolean(ws),
    refetchInterval: (query) => (isActive(query.state.data?.latest_run) ? 2_000 : false),
  });
}

export function useStartAnalysis(ws: string) {
  const client = useQueryClient();
  return useMutation({
    // A fresh key per click: the server refuses a second run while one is active (409).
    // Incremental by default: labels and asks of records analysed before are reused when
    // the models and prompts are unchanged (IMP-86); a full run repeats every call.
    mutationFn: (mode: "incremental" | "full") => api.startAnalysis(ws, crypto.randomUUID(), mode),
    onSettled: () => client.invalidateQueries({ queryKey: ["analysis", ws] }),
  });
}

/** The orchestrator's fixed step order (backend `STEPS`, IMP-32). */
export const stepOrder = ["embed", "classify", "cluster", "stats", "name", "requests"] as const;

/** Plain names for the analysis steps (D06 §1), shown while a run is in progress. */
export const stepLabels: Record<string, string> = {
  embed: "Reading the meaning of each record",
  classify: "Labelling issues, requests and sentiment",
  cluster: "Grouping feedback into themes",
  name: "Naming themes from their evidence",
  requests: "Grouping feature requests",
  stats: "Counting customers and weekly trends",
};

/** The CP-02 taxonomy (FR-THM-01) in words a product manager uses. */
export const categoryLabels: Record<string, string> = {
  bug_report: "Bug reports",
  feature_request: "Feature requests",
  usability_issue: "Usability issues",
  performance_issue: "Performance issues",
  praise: "Praise",
  question: "Questions",
  other: "Other",
};

/** The server's estimate for the current step, in words (shown only once it is given). */
export function formatRemaining(seconds: number): string {
  if (seconds < 60) return "less than a minute left in this step";
  const minutes = Math.ceil(seconds / 60);
  if (minutes < 60) return `about ${String(minutes)} min left in this step`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return `about ${String(hours)} h${rest ? ` ${String(rest)} min` : ""} left in this step`;
}
