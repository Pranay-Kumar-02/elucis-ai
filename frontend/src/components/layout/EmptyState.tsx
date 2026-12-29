import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * An empty state that says why there is nothing here and what to do next (D12 §4).
 * `compact` fits inside a panel or table; the default fills a page area.
 */
export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
  compact = false,
  className,
}: {
  icon?: LucideIcon;
  title: string;
  description?: ReactNode;
  action?: ReactNode;
  compact?: boolean;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-col items-center text-center",
        compact ? "gap-2 px-6 py-8" : "gap-3 px-6 py-14",
        className,
      )}
    >
      {Icon && (
        <span className="flex size-11 items-center justify-center rounded-full border bg-surface-2 text-ink-2">
          <Icon className="size-5" aria-hidden />
        </span>
      )}
      <div className="max-w-md space-y-1">
        <p className="text-section font-semibold text-ink">{title}</p>
        {description && <p className="text-body text-ink-2">{description}</p>}
      </div>
      {action && <div className="mt-1 flex flex-wrap justify-center gap-2">{action}</div>}
    </div>
  );
}
