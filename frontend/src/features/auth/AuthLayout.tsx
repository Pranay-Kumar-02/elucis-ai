import { Fingerprint, Laptop, Link2 } from "lucide-react";
import { useEffect, type ReactNode } from "react";

import { Logo } from "@/components/brand/Logo";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { product } from "@/config/product";
import { ProductPreview } from "@/features/auth/ProductPreview";

/** What the product does, stated plainly: no figures, logos or testimonials we cannot back. */
const proofPoints = [
  { icon: Fingerprint, text: "Personal data masked first" },
  { icon: Laptop, text: "Runs on your own machine" },
  { icon: Link2, text: "Every figure traceable" },
] as const;

/**
 * Public pages (sign-in, registration): "the product, working" on a rail panel (an
 * illustrative preview, labelled as such), the form on mist. On small screens the panel
 * stacks above the form.
 */
export function AuthLayout({
  heading,
  documentTitle,
  description,
  children,
}: {
  heading: string;
  documentTitle: string;
  description: string;
  children: ReactNode;
}) {
  useEffect(() => {
    document.title = `${documentTitle} · ${product.name}`;
  }, [documentTitle]);

  return (
    <div className="grid min-h-svh lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
      <aside className="flex flex-col gap-9 bg-rail px-6 py-8 text-rail-text sm:px-10 lg:px-[60px] lg:py-[60px] lg:short:gap-5 lg:short:py-9">
        <Logo rail short />
        <div className="space-y-5 lg:short:space-y-3">
          <h2 className="text-[2.5rem] leading-[1.04] font-semibold tracking-[-0.035em] text-white sm:text-hero lg:short:text-[2.75rem]">
            Thousands of voices.
            <br />
            One clear answer.
          </h2>
          <p className="max-w-[520px] text-section text-[#b6d3d8] lg:short:text-body">
            {product.shortName} reads every review, ticket and call note, ranks what customers raise
            most, and shows you the exact words behind each number.
          </p>
        </div>
        <ProductPreview />
        <ul className="mt-auto flex flex-wrap gap-x-7 gap-y-3 text-body lg:short:gap-x-5 lg:short:text-small">
          {proofPoints.map(({ icon: Icon, text }) => (
            <li key={text} className="flex items-center gap-2">
              <Icon className="size-4 shrink-0 text-signal" aria-hidden />
              {text}
            </li>
          ))}
        </ul>
      </aside>
      <div className="flex flex-col bg-mist">
        <header className="flex h-16 items-center justify-end px-6">
          <ThemeToggle />
        </header>
        <main className="flex flex-1 items-start justify-center px-6 pt-4 pb-16 lg:pt-[8vh]">
          <div className="w-full max-w-sm">
            <h1 className="text-page font-semibold tracking-[-0.02em]">{heading}</h1>
            <p className="mt-2 text-body text-ink-2">{description}</p>
            {/* Auth fields are 46 px tall: the one form on the page gets room to breathe. */}
            <div className="mt-8 [&_[data-slot=input]]:h-[46px]">{children}</div>
            <p className="mt-10 text-caption text-ink-3">
              The preview <span className="hidden lg:inline">on the left</span>
              <span className="lg:hidden">above</span> is an illustrative example, not real customer
              data.
            </p>
          </div>
        </main>
      </div>
    </div>
  );
}
