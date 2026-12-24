import { useEffect, type ReactNode } from "react";

import { Logo } from "@/components/brand/Logo";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { product } from "@/config/product";
import { LensScene } from "@/features/auth/LensScene";

/**
 * Public pages (sign-in, registration): the promise and the lens scene on the left, the form
 * on a card on the right. On small screens the promise stacks above the form, without the
 * scene, so the form stays within reach.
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
    <div className="grid min-h-svh bg-mist max-lg:grid-rows-[auto_1fr] lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)] dark:bg-[radial-gradient(1200px_600px_at_30%_40%,#103641_0%,var(--mist)_70%)]">
      <aside className="flex flex-col gap-8 bg-[radial-gradient(1000px_560px_at_40%_45%,#103641_0%,#0b1820_75%)] px-6 py-7 text-white sm:px-10 lg:gap-10 lg:px-16 lg:py-14 dark:bg-none lg:short:gap-7 lg:short:py-10">
        <Logo rail short />
        <div className="max-w-2xl space-y-4 lg:space-y-5">
          <h2 className="text-[2.25rem] leading-[1.04] font-semibold tracking-[-0.035em] sm:text-hero xl:text-[4rem] xl:leading-[1.02]">
            Thousands of voices.
            <br />
            One clear answer.
          </h2>
          <p className="max-w-[540px] text-body text-rail-text lg:text-[1.1875rem] lg:leading-[1.55]">
            {product.shortName} reads every review, ticket and call note, ranks what customers raise
            most, and shows the exact words behind each number.
          </p>
        </div>
        <LensScene className="hidden h-auto w-full max-w-[720px] lg:block lg:short:max-w-[600px]" />
        <p className="text-small text-rail-text max-lg:hidden lg:mt-auto">
          Analysis runs on your own machine. Personal details are masked before any AI step.
        </p>
      </aside>
      <div className="flex flex-col">
        <header className="flex h-16 items-center justify-end px-6 max-lg:absolute max-lg:top-3 max-lg:right-0 max-lg:text-white">
          <ThemeToggle />
        </header>
        <main className="flex flex-1 items-start justify-center px-4 pt-6 pb-16 sm:px-6 lg:items-center lg:pt-0 lg:pb-24">
          <div className="w-full max-w-md animate-rise rounded-2xl border bg-card p-6 shadow-[0_30px_80px_rgb(0_0_0/0.12)] sm:p-10 dark:bg-card/75 dark:shadow-[0_30px_80px_rgb(0_0_0/0.35)]">
            <h1 className="text-title font-semibold tracking-[-0.02em]">{heading}</h1>
            <p className="mt-1.5 text-body text-ink-2">{description}</p>
            {/* Auth fields are 46 px tall: the one form on the page gets room to breathe. */}
            <div className="mt-7 [&_[data-slot=input]]:h-[46px]">{children}</div>
          </div>
        </main>
      </div>
    </div>
  );
}
