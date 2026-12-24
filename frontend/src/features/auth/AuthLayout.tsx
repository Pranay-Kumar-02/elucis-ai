import { useEffect, type ReactNode } from "react";

import { Logo } from "@/components/brand/Logo";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { product } from "@/config/product";
import { SculptureScene } from "@/features/auth/SculptureScene";
import { cn } from "@/lib/utils";

/** What the product promises, in the order people ask about it. */
const POINTS = [
  { text: "Runs on your own machine", dot: "bg-bar" },
  { text: "Personal details masked before any AI step", dot: "bg-bar" },
  { text: "Every number traced to real customer words", dot: "bg-pink" },
] as const;

/**
 * Public pages (sign-in, registration): the promise on the left, the sculpture in the middle
 * and the form on a glass card on the right. On small screens they stack, with the form ahead
 * of the three points so it stays within reach.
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
    <div className="relative flex min-h-svh flex-col overflow-x-clip bg-mist bg-[radial-gradient(560px_560px_at_50%_50%,rgb(255_120_172/0.16),transparent_70%),radial-gradient(760px_520px_at_72%_88%,rgb(168_213_227/0.18),transparent_70%)] dark:bg-[radial-gradient(560px_560px_at_50%_50%,rgb(255_120_172/0.16),transparent_70%),radial-gradient(760px_520px_at_72%_88%,rgb(168_213_227/0.1),transparent_70%)]">
      <header className="flex items-center justify-between px-5 pt-5 sm:px-10 lg:px-16 lg:pt-9 lg:short:pt-6">
        <Logo short />
        <ThemeToggle />
      </header>
      <div className="mx-auto grid w-full max-w-[1680px] flex-1 content-start gap-x-10 gap-y-6 px-5 pt-6 pb-12 sm:px-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,25rem)] lg:content-center lg:px-16 lg:pt-2 xl:grid-cols-[minmax(0,1.05fr)_minmax(0,1.2fr)_minmax(0,23.75rem)] xl:grid-rows-[auto_auto] xl:gap-x-6">
        <section
          aria-labelledby="promise"
          className="space-y-4 max-lg:text-center lg:space-y-5 xl:self-end"
        >
          <h2
            id="promise"
            className="text-[2.125rem] leading-[1.04] font-semibold tracking-[-0.035em] text-balance sm:text-hero 2xl:text-[3.875rem]"
          >
            Thousands of voices. One clear answer.
          </h2>
          <p className="text-body text-ink-2 max-lg:mx-auto max-lg:max-w-lg lg:max-w-[30rem] lg:text-[1.125rem] lg:leading-[1.6]">
            {product.shortName} reads every review, ticket and call note, ranks what customers raise
            most, and shows the exact words behind each number.
          </p>
        </section>
        <SculptureScene className="pointer-events-none mx-auto w-full max-w-[13rem] max-lg:-my-7 sm:max-w-[18rem] lg:-my-10 lg:max-w-[21rem] xl:col-start-2 xl:row-span-2 xl:row-start-1 xl:-mx-10 xl:my-0 xl:w-[calc(100%+5rem)] xl:max-w-[46rem] xl:self-center" />
        <main className="relative mx-auto w-full max-w-md self-center lg:col-start-2 lg:row-span-3 lg:row-start-1 xl:col-start-3 xl:row-span-2">
          <div className="animate-rise rounded-[1.25rem] border border-ink/12 bg-surface/70 p-6 shadow-[0_30px_80px_rgb(17_20_57/0.16)] backdrop-blur-xl sm:p-9 dark:bg-white/5 dark:shadow-[0_30px_80px_rgb(0_0_0/0.35)]">
            <h1 className="text-title font-semibold tracking-[-0.02em]">{heading}</h1>
            <p className="mt-1.5 text-body text-ink-2">{description}</p>
            {/* Auth fields are 46 px tall: the one form on the page gets room to breathe. */}
            <div className="mt-6 [&_[data-slot=input]]:h-[46px]">{children}</div>
          </div>
        </main>
        <section
          aria-label="What you can rely on"
          className="max-lg:mx-auto lg:col-start-1 xl:row-start-2 xl:self-start"
        >
          <ul className="space-y-3 text-body">
            {POINTS.map((point) => (
              <li key={point.text} className="flex items-center gap-2.5">
                <span aria-hidden className={cn("size-2 shrink-0 rounded-full", point.dot)} />
                {point.text}
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
