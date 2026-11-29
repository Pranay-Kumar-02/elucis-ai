import { Check } from "lucide-react";

import { cn } from "@/lib/utils";

const STEPS = ["Choose feedback", "Match columns", "Check records", "Import"] as const;

/** Where the user is in the import flow (UI-02, UI-03). `current` is 0-based. */
export function ImportSteps({ current }: { current: number }) {
  return (
    <ol aria-label="Import steps" className="flex flex-wrap items-center gap-x-2 gap-y-2">
      {STEPS.map((label, i) => {
        const done = i < current;
        const active = i === current;
        return (
          <li
            key={label}
            aria-current={active ? "step" : undefined}
            className="flex items-center gap-2"
          >
            <span
              className={cn(
                "tabular flex size-6 shrink-0 items-center justify-center rounded-full border text-caption font-semibold transition-colors duration-200",
                done && "border-primary bg-primary text-primary-foreground",
                active && "border-primary text-primary",
                !done && !active && "text-muted-foreground",
              )}
            >
              {done ? <Check className="size-3.5" aria-label="Done" /> : i + 1}
            </span>
            <span
              className={cn(
                "text-small",
                active ? "font-medium text-foreground" : "text-muted-foreground",
              )}
            >
              {label}
            </span>
            {i < STEPS.length - 1 && (
              <span aria-hidden className="mx-1 hidden h-px w-8 bg-border sm:block" />
            )}
          </li>
        );
      })}
    </ol>
  );
}
