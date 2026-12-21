import { tokensText } from "@/components/usage/format";
import type { TokenUsage } from "@/lib/api/types";

/**
 * Model tokens of a run or an output, as the model server counted them (IMP-82): the total,
 * then each part (stage, PRD, stories) in the order given.
 */
export function TokenUsageList({
  usage,
  labels,
  title = "Model tokens",
}: {
  usage: TokenUsage;
  labels: Record<string, string>;
  title?: string;
}) {
  const order = Object.keys(labels);
  const parts = Object.entries(usage.parts).sort(
    ([a], [b]) => (order.indexOf(a) + 1 || 99) - (order.indexOf(b) + 1 || 99),
  );
  return (
    <div className="space-y-1.5">
      <h3 className="text-caption font-medium text-muted-foreground">
        {title} · {tokensText(usage)}
      </h3>
      {parts.length > 1 && (
        <ul className="space-y-0.5 text-small text-ink-2" aria-label={title}>
          {parts.map(([name, t]) => (
            <li key={name}>
              <span className="text-ink">{labels[name] ?? name}</span>: {tokensText(t)}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
