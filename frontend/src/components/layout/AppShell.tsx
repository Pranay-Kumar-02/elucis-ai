import { Menu, X } from "lucide-react";
import { Suspense, useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useMatches } from "react-router";

import { Logo } from "@/components/brand/Logo";
import { footerNav, mainNav, type NavItem } from "@/components/layout/nav";
import { PageSkeleton } from "@/components/layout/PageSkeleton";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { Button } from "@/components/ui/button";
import { product } from "@/config/product";
import { UserMenu } from "@/features/auth/UserMenu";
import { AiRuntimeBanner } from "@/features/system/AiRuntimeBanner";
import { ModelPill } from "@/features/system/ModelPill";
import { StatusIndicator } from "@/features/system/StatusIndicator";
import { AssistantDock } from "@/features/assistant/AssistantDock";
import { HeaderSearch } from "@/features/search/HeaderSearch";
import { useActiveWorkspace } from "@/features/workspaces/active";
import { WorkspaceSwitcher } from "@/features/workspaces/WorkspaceSwitcher";
import { cn } from "@/lib/utils";

export interface RouteHandle {
  title?: string;
}

function NavEntry({ item }: { item: NavItem }) {
  const { label, icon: Icon, to, end } = item;
  return (
    <NavLink
      to={to}
      end={end ?? false}
      className={({ isActive }) =>
        cn(
          "relative flex items-center gap-3 rounded-lg px-3 py-2 text-body text-rail-text transition-colors duration-150 hover:bg-rail-raised hover:text-white short:py-1.5",
          // Active: raised surface plus the marigold marker on its left edge.
          isActive &&
            "bg-rail-raised font-medium text-white before:absolute before:inset-y-1.5 before:left-0 before:w-0.5 before:rounded-full before:bg-marigold",
        )
      }
    >
      <Icon className="size-4 shrink-0" aria-hidden />
      {label}
    </NavLink>
  );
}

function Sidebar({ className }: { className?: string }) {
  return (
    <aside
      className={cn(
        "flex w-64 shrink-0 flex-col border-r border-sidebar-border bg-rail text-rail-text [--ring:var(--marigold-hover)]",
        className,
      )}
    >
      <div className="flex h-16 items-center px-5">
        <Logo rail />
      </div>
      <div className="px-3 pb-1">
        <WorkspaceSwitcher />
      </div>
      <nav aria-label="Main" className="flex-1 space-y-5 overflow-y-auto px-3 py-4 short:space-y-3">
        {mainNav.map((group) => (
          <div key={group.label ?? "overview"}>
            {group.label && (
              <p className="px-3 pb-1.5 text-small text-rail-heading" aria-hidden>
                {group.label}
              </p>
            )}
            <ul className="space-y-0.5" aria-label={group.label ?? "Overview"}>
              {group.items.map((item) => (
                <li key={item.label}>
                  <NavEntry item={item} />
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>
      <div className="space-y-0.5 px-3 pt-2 pb-4">
        <ul>
          {footerNav.map((item) => (
            <li key={item.label}>
              <NavEntry item={item} />
            </li>
          ))}
        </ul>
        <StatusIndicator />
      </div>
    </aside>
  );
}

export function AppShell() {
  const matches = useMatches();
  const location = useLocation();
  const { active } = useActiveWorkspace();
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
      {/* Keyboard users skip the navigation; hidden until it has focus. */}
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-md focus:bg-card focus:px-4 focus:py-2 focus:text-body focus:font-medium focus:text-ink focus:shadow-md focus:outline-2 focus:outline-ring"
      >
        Skip to main content
      </a>
      <Sidebar className="sticky top-0 hidden h-svh md:flex print:hidden" />
      {menuOpen && (
        <div className="fixed inset-0 z-40 flex md:hidden">
          <Sidebar className="relative z-50 h-full" />
          <button
            type="button"
            aria-label="Close navigation"
            className="flex-1 bg-black/60"
            onClick={() => {
              setMenuOpen(false);
            }}
          />
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b bg-mist px-4 md:px-8 lg:px-10 print:hidden">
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
          <nav aria-label="Breadcrumb" className="min-w-0">
            <ol className="flex min-w-0 items-center gap-2 text-small">
              {active && (
                <li className="hidden min-w-0 items-center gap-2 text-ink-2 sm:flex">
                  <span className="truncate">{active.workspace_name}</span>
                  <span aria-hidden>/</span>
                </li>
              )}
              <li aria-current="page" className="truncate font-medium text-ink">
                {title}
              </li>
            </ol>
          </nav>
          <div className="ml-auto flex min-w-0 flex-1 items-center justify-end gap-2">
            {active && <HeaderSearch />}
            <ModelPill />
            <ThemeToggle />
            <UserMenu />
          </div>
        </header>
        <div className="print:hidden">
          <AiRuntimeBanner />
        </div>
        <main
          id="main"
          tabIndex={-1}
          className="mx-auto w-full max-w-7xl flex-1 px-4 pt-7 pb-28 outline-none md:px-8 md:pt-9 lg:px-10 print:max-w-none print:p-0"
        >
          <Suspense fallback={<PageSkeleton />}>
            <Outlet />
          </Suspense>
        </main>
      </div>
      <AssistantDock />
    </div>
  );
}
