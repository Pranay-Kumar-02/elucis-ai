import { product } from "@/config/product";
import { cn } from "@/lib/utils";

/** Brand mark: a lens that gathers many voices into one marigold beam. `rail` is for dark panels. */
export function LogoMark({ className, rail = false }: { className?: string; rail?: boolean }) {
  return (
    <svg
      viewBox="0 0 32 32"
      aria-hidden
      className={cn("size-7 shrink-0 fill-none", rail ? "stroke-white" : "stroke-ink", className)}
    >
      <circle cx="16" cy="16" r="13" strokeWidth="1.5" />
      <path d="M5 16h7" strokeWidth="1.5" className={rail ? "stroke-rail-text" : "stroke-ink-3"} />
      <path d="M19 16h9" strokeWidth="2.5" strokeLinecap="round" className="stroke-marigold" />
      <ellipse cx="16" cy="16" rx="3" ry="8" strokeWidth="1.5" />
    </svg>
  );
}

export function Logo({
  className,
  rail = false,
  short = false,
}: {
  className?: string;
  rail?: boolean;
  /** The short name ("Elucis"), for marketing-style panels. */
  short?: boolean;
}) {
  return (
    <div className={cn("flex items-center gap-2.5", className)}>
      <LogoMark rail={rail} />
      <span className={cn("text-section font-semibold tracking-[-0.01em]", rail && "text-white")}>
        {short ? product.shortName : product.name}
      </span>
    </div>
  );
}
