import { product } from "@/config/product";
import { cn } from "@/lib/utils";

/** Brand mark: a lens that gathers many voices into one gold beam. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 32 32"
      aria-hidden
      className={cn("size-7 shrink-0 fill-none stroke-ink", className)}
    >
      <circle cx="16" cy="16" r="13" strokeWidth="1.5" />
      <path d="M5 16h7" strokeWidth="1.5" className="stroke-ink-3" />
      <path d="M19 16h9" strokeWidth="2.5" strokeLinecap="round" className="stroke-accent" />
      <ellipse cx="16" cy="16" rx="3" ry="8" strokeWidth="1.5" />
    </svg>
  );
}

export function Logo({
  className,
  short = false,
}: {
  className?: string;
  /** The short name ("Elucis"), for marketing-style panels. */
  short?: boolean;
}) {
  return (
    <div className={cn("flex items-center gap-2.5", className)}>
      <LogoMark />
      <span className="text-section font-semibold tracking-[-0.01em]">
        {short ? product.shortName : product.name}
      </span>
    </div>
  );
}
