import { Trash2 } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * In place of a quote whose record was permanently deleted (IMP-89). The citation stays so the
 * statement still shows it lost evidence; the customer words are gone and cannot be opened.
 */
export function DeletedQuote({ label, className }: { label: ReactNode; className?: string }) {
  return (
    <figure
      className={cn(
        "flex items-start gap-3 rounded-xl border border-dashed border-hairline px-4 py-3.5",
        className,
      )}
    >
      <Trash2 className="mt-0.5 size-4 shrink-0 text-ink-3" aria-hidden />
      <figcaption className="text-small text-ink-3">
        <span className="font-semibold text-ink-2">{label}</span> · Record deleted. Its text is no
        longer kept anywhere.
      </figcaption>
    </figure>
  );
}
