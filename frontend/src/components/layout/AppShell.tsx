import { Menu, X } from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useMatches } from "react-router";

import { Logo } from "@/components/brand/Logo";
import { footerNav, mainNav, UNAVAILABLE_HINT, type NavItem } from "@/components/layout/nav";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { product } from "@/config/product";
import { Button } from "@/components/ui/button";
import { UserMenu } from "@/features/auth/UserMenu";
import { AiRuntimeBanner } from "@/features/system/AiRuntimeBanner";
import { StatusIndicator } from "@/features/system/StatusIndicator";
import { WorkspaceSwitcher } from "@/features/workspaces/WorkspaceSwitcher";
import { cn } from "@/lib/utils";

export interface RouteHandle {
  title?: string;
}

function NavEntry({ item }: { item: NavItem }) {
  const { label, icon: Icon, to, end } = item;
  const base =
    "relative flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-body transition-colors duration-150";
  if (!to) {
    return (
      <span
        aria-disabled="true"
        title={UNAVAILABLE_HINT}
        className={cn(base, "cursor-default py-1 text-small text-muted-foreground/80")}
      >
        <Icon className="size-4 opacity-70" aria-hidden />
        {label}
      </span>
    );
  }
  return (
    <NavLink
      to={to}
      end={end ?? false}
      className={({ isActive }) =>
        cn(
          base,
          "text-sidebar-foreground hover:bg-accent hover:text-accent-foreground",
          isActive &&
            "bg-accent font-medium text-accent-foreground before:absolute before:inset-y-1.5 before:-left-2.5 before:w-0.5 before:rounded-full before:bg-primary",
        )
      }
    >
      <Icon className="size-4" aria-hidden />
      {label}
    </NavLink>
  );
}

function Sidebar({ className }: { className?: string }) {
  const available = mainNav.filter((item) => item.to);
  const upcoming = mainNav.filter((item) => !item.to);
  return (
    <aside
      className={cn(
        "flex w-60 shrink-0 flex-col border-r border-sidebar-border bg-sidebar text-sidebar-foreground",
        className,
      )}
    >
      <div className="flex h-14 items-center px-5">
        <Logo />
      </div>
      <nav aria-label="Main" className="flex-1 overflow-y-auto px-2.5 py-4">
        <ul className="space-y-0.5">
          {available.map((item) => (
            <li key={item.label}>
              <NavEntry item={item} />
            </li>
          ))}
        </ul>
        {upcoming.length > 0 && (
          <div className="mt-6">
            <p className="px-2.5 pb-1.5 text-caption font-medium text-muted-foreground">
              Coming next
            </p>
            <ul>
              {upcoming.map((item) => (
                <li key={item.label}>
                  <NavEntry item={item} />
                </li>
              ))}
            </ul>
          </div>
        )}
      </nav>
      <div className="border-t border-sidebar-border px-2.5 py-3">
        <ul className="space-y-0.5">
          {footerNav.map((item) => (
            <li key={item.label}>
              <NavEntry item={item} />
            </li>
          ))}
        </ul>
      </div>
    </aside>
  );
}

export function AppShell() {
  const matches = useMatches();
  const location = useLocation();
  // The mobile menu belongs to the page it was opened on, so navigating closes it.
  const [menuPath, setMenuPath] = useState<string | null>(null);
  const menuOpen = menuPath === location.pathname;
  const setMenuOpen = (open: boolean) => {
    setMenuPath(open ? location.pathname : null);
  };
  const title =
    [...matches]
      .reverse()
      .map((m) => (m.handle as RouteHandle | undefined)?.title)
      .find(Boolean) ?? "";

  useEffect(() => {
    document.title = title ? `${title} · ${product.name}` : product.name;
  }, [title]);

  return (
    <div className="flex min-h-svh">
      <Sidebar className="sticky top-0 hidden h-svh md:flex" />
      {menuOpen && (
        <div className="fixed inset-0 z-40 flex md:hidden">
          <Sidebar className="relative z-50 h-full shadow-xl" />
          <button
            type="button"
            aria-label="Close navigation"
            className="flex-1 bg-foreground/30"
            onClick={() => {
              setMenuOpen(false);
            }}
          />
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b bg-background/85 px-4 backdrop-blur-md md:px-8">
          <Button
            variant="ghost"
            size="icon"
            className="md:hidden"
            aria-label={menuOpen ? "Close navigation" : "Open navigation"}
            onClick={() => {
              setMenuOpen(!menuOpen);
            }}
          >
            {menuOpen ? <X /> : <Menu />}
          </Button>
          {/* Pages carry their own heading; the bar repeats it only on small screens. */}
          <p className="text-heading font-medium md:hidden">{title}</p>
          <WorkspaceSwitcher />
          <div className="ml-auto flex items-center gap-1">
            <StatusIndicator />
            <ThemeToggle />
            <UserMenu />
          </div>
        </header>
        <AiRuntimeBanner />
        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-8 md:px-8 md:py-10">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
