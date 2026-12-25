import type { ReactNode } from "react";

/** The page's one heading: title, a short description, optional metadata and actions. */
export function PageHeader({
  title,
  description,
  meta,
  actions,
}: {
  title: string;
  description?: ReactNode;
  meta?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-x-6 gap-y-4">
      <div className="max-w-2xl min-w-0">
        <h1 className="heading-gradient text-page font-semibold tracking-[-0.02em]">{title}</h1>
        {description && <p className="mt-2 text-body text-ink-2">{description}</p>}
        {meta && <div className="mt-2 text-small text-muted-foreground">{meta}</div>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}
