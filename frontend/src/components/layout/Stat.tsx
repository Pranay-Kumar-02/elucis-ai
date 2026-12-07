import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * Key figures as one ledger: a single panel split into cells by hairlines, not a grid of
 * identical cards. Figures are tabular so columns of numbers line up.
 */
export function StatRow({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <dl
      className={cn(
        "grid grid-cols-2 gap-px overflow-hidden rounded-xl border bg-hairline sm:grid-cols-[repeat(auto-fit,minmax(10rem,1fr))] max-sm:[&>*:last-child:nth-child(odd)]:col-span-2",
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
    <div className="flex flex-col gap-1.5 bg-card px-5 py-5">
      <dt className="text-small font-medium text-ink-2">{label}</dt>
      <dd
        className={cn(
          "text-stat font-semibold tracking-[-0.02em]",
          tone === "success" && "text-success",
          tone === "attention" && "text-ember",
          tone === "destructive" && "text-destructive",
        )}
      >
        {value}
      </dd>
      {hint && <dd className="text-small text-ink-3">{hint}</dd>}
    </div>
  );
}
