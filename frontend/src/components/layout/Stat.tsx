import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * Key figures side by side, one quiet tile each. Figures are tabular so columns of numbers
 * line up.
 */
export function StatRow({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <dl
      className={cn(
        "grid grid-cols-2 gap-3 sm:grid-cols-[repeat(auto-fit,minmax(10rem,1fr))] max-sm:[&>*:last-child:nth-child(odd)]:col-span-2",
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
  word = false,
}: {
  label: ReactNode;
  value: ReactNode;
  hint?: ReactNode;
  tone?: "default" | "success" | "attention" | "destructive";
  /** The value is a word such as a status, so it is set smaller than a figure. */
  word?: boolean;
}) {
  return (
    <div className="flex flex-col gap-1.5 rounded-xl border bg-card p-5">
      <dt className="text-small text-ink-2">{label}</dt>
      <dd
        className={cn(
          "font-semibold tracking-[-0.02em]",
          word ? "text-section" : "text-stat",
          tone === "success" && "text-success",
          tone === "attention" && "text-accent-text",
          tone === "destructive" && "text-destructive",
        )}
      >
        {value}
      </dd>
      {hint && <dd className="text-small text-ink-3">{hint}</dd>}
    </div>
  );
}
