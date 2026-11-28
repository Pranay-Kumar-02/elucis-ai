import { Inbox, Layers, Quote } from "lucide-react";
import { useEffect, type ReactNode } from "react";

import { Logo } from "@/components/brand/Logo";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { product } from "@/config/product";

/** What the product does, stated plainly: no figures, logos or quotes we cannot back. */
const capabilities = [
  {
    icon: Inbox,
    title: "Bring feedback together",
    text: "Reviews, support tickets and call transcripts from CSV, JSON or text, checked row by row.",
  },
  {
    icon: Layers,
    title: "See what matters most",
    text: "Pain points, themes and feature requests, ranked by how many customers raise them.",
  },
  {
    icon: Quote,
    title: "Decide on evidence",
    text: "Every figure opens the customer feedback behind it. Personal data is masked first.",
  },
] as const;

/** Public pages (sign-in, registration): what the product is on one side, the form on the other. */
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
    <div className="grid min-h-svh lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      <aside className="hidden flex-col justify-between border-r bg-sidebar px-12 py-10 lg:flex">
        <Logo />
        <div className="max-w-md">
          <h2 className="text-display font-semibold tracking-[-0.02em]">{product.description}</h2>
          <ul className="mt-10 space-y-7">
            {capabilities.map(({ icon: Icon, title: heading, text }) => (
              <li key={heading} className="flex gap-4">
                <span className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-lg border bg-card text-primary">
                  <Icon className="size-4.5" aria-hidden />
                </span>
                <div>
                  <p className="font-medium">{heading}</p>
                  <p className="mt-0.5 text-small text-muted-foreground">{text}</p>
                </div>
              </li>
            ))}
          </ul>
        </div>
        <p className="text-small text-muted-foreground">{product.tagline}</p>
      </aside>
      <div className="flex flex-col">
        <header className="flex h-16 items-center justify-between px-6 lg:justify-end">
          <Logo className="lg:hidden" />
          <ThemeToggle />
        </header>
        <main className="flex flex-1 items-start justify-center px-6 pt-[10vh] pb-16">
          <div className="w-full max-w-sm">
            <h1 className="text-page font-semibold tracking-[-0.015em]">{title}</h1>
            <p className="mt-1 text-body text-muted-foreground">{description}</p>
            <div className="mt-8">{children}</div>
          </div>
        </main>
      </div>
    </div>
  );
}
