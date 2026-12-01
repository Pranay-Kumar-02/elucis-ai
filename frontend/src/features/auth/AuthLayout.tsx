import { Check } from "lucide-react";
import { useEffect, type ReactNode } from "react";

import { Logo } from "@/components/brand/Logo";
import { PullQuote } from "@/components/evidence/PullQuote";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { product } from "@/config/product";

/** What the product does, stated plainly: no figures, logos or testimonials we cannot back. */
const proofPoints = [
  "Personal data is masked before anything is analysed.",
  "Analysis runs on local models through Ollama.",
  "Every figure opens the customer feedback behind it.",
] as const;

/**
 * A real review, quoted exactly as published in the CC BY 4.0 evaluation dataset
 * (Zenodo, DOI 10.5281/zenodo.15852840), and captioned as an example.
 */
const EXAMPLE_QUOTE = "keeps logging out account for doing absolutely nothing";

/** Public pages (sign-in, registration): the brand panel on one side, the form on the other. */
export function AuthLayout({
  title,
  description,
  children,
}: {
  title: string;
  description: string;
  children: ReactNode;
}) {
  useEffect(() => {
    document.title = `${title} · ${product.name}`;
  }, [title]);

  return (
    <div className="grid min-h-svh lg:grid-cols-[minmax(0,6fr)_minmax(0,5fr)]">
      <aside className="hidden flex-col justify-between bg-rail px-14 py-10 text-rail-text lg:flex">
        <Logo rail />
        <div className="max-w-lg space-y-8">
          <div className="space-y-4">
            <h2 className="text-display font-semibold tracking-[-0.025em] text-white">
              Hear every customer. Decide on evidence.
            </h2>
            <p className="text-section text-rail-muted">{product.description}</p>
          </div>
          <PullQuote
            text={EXAMPLE_QUOTE}
            caption={
              <span title="Zenodo, DOI 10.5281/zenodo.15852840, CC BY 4.0">
                Example from a public review dataset
              </span>
            }
          />
          <ul className="space-y-3">
            {proofPoints.map((point) => (
              <li key={point} className="flex items-start gap-3 text-body">
                <Check className="mt-1 size-4 shrink-0 text-signal" aria-hidden />
                {point}
              </li>
            ))}
          </ul>
        </div>
        <p className="text-small text-rail-muted">
          Example quote: Zenodo dataset 10.5281/zenodo.15852840, CC BY 4.0.
        </p>
      </aside>
      <div className="flex flex-col bg-mist">
        <header className="flex h-16 items-center justify-between px-6 lg:justify-end">
          <Logo className="lg:hidden" />
          <ThemeToggle />
        </header>
        <main className="flex flex-1 items-start justify-center px-6 pt-[10vh] pb-16">
          <div className="w-full max-w-sm">
            <h1 className="text-page font-semibold tracking-[-0.02em]">{title}</h1>
            <p className="mt-2 text-body text-ink-2">{description}</p>
            {/* Auth fields are 46 px tall: the one form on the page gets room to breathe. */}
            <div className="mt-8 [&_[data-slot=input]]:h-[46px]">{children}</div>
          </div>
        </main>
      </div>
    </div>
  );
}
