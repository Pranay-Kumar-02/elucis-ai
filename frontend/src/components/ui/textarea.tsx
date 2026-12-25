import type * as React from "react";

import { cn } from "@/lib/utils";

function Textarea({ className, ...props }: React.ComponentProps<"textarea">) {
  return (
    <textarea
      data-slot="textarea"
      className={cn(
        "min-h-32 w-full rounded-md border border-input bg-field px-3 py-2 text-body outline-none placeholder:text-muted-foreground",
        "focus-visible:border-accent focus-visible:ring-[3px] focus-visible:ring-accent/25 disabled:opacity-50",
        className,
      )}
      {...props}
    />
  );
}

export { Textarea };
