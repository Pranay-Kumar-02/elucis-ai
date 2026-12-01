import { Cpu } from "lucide-react";

import { useModelRuntimeHealth } from "@/features/system/queries";

/**
 * The generation model the analysis uses, from the model-runtime health check. The API
 * lists the chat model first, then the embedding model. Shown only when the runtime is up
 * and the model is installed; the AI banner explains anything else.
 */
export function ModelPill() {
  const { data } = useModelRuntimeHealth();
  const [model, installed] = Object.entries(data?.models ?? {})[0] ?? [];
  if (data?.status !== "ok" || !model || !installed) return null;
  return (
    <span
      title="Analysis runs on a local model; feedback does not leave this machine."
      className="hidden items-center gap-1.5 rounded-full border border-hairline bg-card px-3 py-1 text-small text-ink-2 sm:inline-flex"
    >
      <Cpu className="size-3.5 text-lagoon" aria-hidden />
      <span className="font-medium text-ink">{model}</span>
      <span aria-hidden>·</span>
      runs locally
    </span>
  );
}
