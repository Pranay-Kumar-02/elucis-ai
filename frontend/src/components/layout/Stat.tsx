import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * Key figures as one row with dividers, not a grid of identical cards. Standalone values
 * keep proportional figures (tabular figures look loose at this size).
 */
export function StatRow({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <dl
      className={cn(
        "grid grid-cols-2 gap-px overflow-hidden rounded-xl border bg-border sm:grid-cols-[repeat(auto-fit,minmax(9rem,1fr))]",
        className,
      )}
    >
      {children}
    </dl>
  );
}

export function Stat({
  label,
  value,
  hint,
  tone = "default",
}: {
  label: ReactNode;
  value: ReactNode;
  hint?: ReactNode;
  tone?: "default" | "success" | "attention" | "destructive";
}) {
  return (
    <div className="flex flex-col gap-1 bg-card px-5 py-4">
      <dt className="text-small text-muted-foreground">{label}</dt>
      <dd
        className={cn(
          "text-page font-semibold tracking-[-0.01em] proportional-nums",
          tone === "success" && "text-success",
          tone === "attention" && "text-evidence-foreground",
          tone === "destructive" && "text-destructive",
        )}
      >
        {value}
      </dd>
      {hint && <p className="text-caption text-muted-foreground">{hint}</p>}
    </div>
  );
}
