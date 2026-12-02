import { Activity, ArrowUpRight, Minus, TrendingUp } from "lucide-react";

import { PainBadge, ShareBar } from "@/components/evidence/Chips";
import { PullQuote } from "@/components/evidence/PullQuote";
import { cn } from "@/lib/utils";

/*
 * ILLUSTRATION ONLY. A static picture of the Insights page for the public sign-in and
 * registration pages. Every name, number and quote below is invented for the picture and is
 * labelled "Illustrative example" on screen; nothing here is, or may ever be, fed from real
 * data or the API.
 */
const ROWS = [
  { name: "Checkout fails with saved cards", kind: "pain", count: 312, trend: "up", bar: 1 },
  { name: "Sync between devices is slow", kind: "pain", count: 188, trend: "flat", bar: 0.6 },
  { name: "Export reports to CSV", kind: "request", count: 141, trend: "up", bar: 0.45 },
] as const;

function Trend({ trend, pain }: { trend: "up" | "flat"; pain: boolean }) {
  if (trend === "flat") {
    return (
      <span className="inline-flex items-center gap-1 text-small text-ink-3">
        <Minus className="size-3.5" aria-hidden />
        steady
      </span>
    );
  }
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 text-small font-medium",
        pain ? "text-ember" : "text-lagoon",
      )}
    >
      <TrendingUp className="size-3.5" aria-hidden />
      rising
    </span>
  );
}

/** "The product, working": an illustrative Insights card for the auth brand panel. */
export function ProductPreview() {
  return (
    <figure
      aria-label="Illustrative example of the Insights page"
      className="w-full max-w-[640px] rounded-2xl bg-card p-5 text-left text-ink shadow-[0_30px_60px_-30px_rgba(0,0,0,0.55)] sm:p-6 dark:border dark:border-hairline lg:short:max-w-[560px] lg:short:p-4"
    >
      <div className="flex items-center justify-between gap-3">
        <span className="inline-flex items-center gap-2 text-small font-semibold">
          <Activity className="size-4 text-lagoon" aria-hidden />
          Insights
        </span>
        <span className="text-caption text-ink-3">Illustrative example</span>
      </div>

      <p className="mt-4 text-small text-ink-3 lg:short:mt-2">
        This week · 4,812 pieces of feedback
      </p>
      <p className="mt-1 text-section font-semibold tracking-[-0.01em] text-balance">
        <span className="text-ember">Checkout failures</span> are the loudest pain point.
      </p>

      <ol className="mt-4 space-y-1 lg:short:mt-2 lg:short:space-y-0">
        {ROWS.map((row, i) => {
          const pain = row.kind === "pain";
          return (
            <li
              key={row.name}
              className={cn(
                "grid grid-cols-[1.75rem_minmax(0,1fr)_auto] items-start gap-x-3 rounded-lg px-3 py-2.5 lg:short:py-1.5",
                i === 0 && "bg-lagoon-tint",
              )}
            >
              <span
                className={cn(
                  "text-heading leading-6 font-semibold",
                  i === 0 ? "text-lagoon" : "text-ink-3/70",
                )}
              >
                {i + 1}
              </span>
              <span className="min-w-0 space-y-2">
                <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <span className="text-small font-semibold">{row.name}</span>
                  {pain ? (
                    <PainBadge />
                  ) : (
                    <span className="inline-flex items-center rounded-full bg-lagoon-tint px-2.5 py-0.5 text-caption font-medium text-lagoon">
                      Request
                    </span>
                  )}
                </span>
                <ShareBar share={row.bar} max={1} pain={pain} />
              </span>
              <span className="text-right leading-tight">
                <span className="block text-small font-semibold">{row.count}</span>
                <Trend trend={row.trend} pain={pain} />
              </span>
            </li>
          );
        })}
      </ol>

      <PullQuote
        compact
        className="mt-4 lg:short:mt-2"
        text="I tried three times and the payment just kept spinning. Ended up buying it somewhere else."
        highlight="the payment just kept spinning"
        caption="App review · cited in theme"
        action={
          <span className="inline-flex items-center gap-1 rounded-full bg-lagoon-tint px-3 py-1 text-small font-medium text-lagoon">
            312 customers
            <ArrowUpRight className="size-3.5" aria-hidden />
          </span>
        }
      />
    </figure>
  );
}
