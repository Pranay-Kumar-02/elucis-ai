import type { ComponentProps, ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * A bordered surface for one block of work (a form, a table, a report). Pages combine it
 * with plain, borderless sections so not everything is the same card.
 */
export function Panel({ className, ...props }: ComponentProps<"section">) {
  return (
    <section
      className={cn("rounded-xl border bg-card text-card-foreground shadow-xs", className)}
      {...props}
    />
  );
}

export function PanelHeader({
  title,
  description,
  actions,
  id,
  className,
}: {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  id?: string;
  className?: string;
}) {
  return (
    <header
      className={cn(
        "flex flex-wrap items-start justify-between gap-x-6 gap-y-3 border-b px-6 py-4",
        className,
      )}
    >
      <div className="min-w-0 flex-1 basis-64">
        <h2 id={id} className="text-heading font-semibold">
          {title}
        </h2>
        {description && <p className="mt-0.5 text-small text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

export function PanelBody({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("px-6 py-5", className)} {...props} />;
}

/** A borderless section heading for page areas that are not panels. */
export function SectionHeader({
  title,
  description,
  actions,
  id,
}: {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  id?: string;
}) {
  return (
    <div className="mb-3 flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
      <div className="min-w-0">
        <h2 id={id} className="text-title font-semibold tracking-[-0.01em]">
          {title}
        </h2>
        {description && <p className="mt-0.5 text-small text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}
