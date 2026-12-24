import { Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

const isTyping = (el: EventTarget | null) =>
  el instanceof HTMLElement &&
  (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName));

/**
 * The search box in the top bar (IMP-88). Enter opens `/search?q=`; Ctrl K (or Cmd K)
 * focuses it from anywhere, and "/" from anywhere that is not a text field. On small screens it is an icon that opens the page.
 */
export function HeaderSearch() {
  const navigate = useNavigate();
  const location = useLocation();
  const [text, setText] = useState("");
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const command = e.key.toLowerCase() === "k" && (e.ctrlKey || e.metaKey) && !e.altKey;
      const slash = e.key === "/" && !e.metaKey && !e.ctrlKey && !e.altKey && !isTyping(e.target);
      if (!command && !slash) return;
      // The search page has its own box; on small screens the box is hidden behind an icon.
      const box = input.current ?? document.querySelector<HTMLInputElement>("main [type=search]");
      if (box?.offsetParent) {
        e.preventDefault();
        box.focus();
      } else if (command) {
        e.preventDefault();
        void navigate("/search");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
    };
  }, [navigate]);

  if (location.pathname === "/search") return null; // the page has its own box

  return (
    <>
      <form
        role="search"
        className="hidden min-w-0 flex-1 lg:block lg:max-w-105"
        onSubmit={(e) => {
          e.preventDefault();
          const q = text.trim();
          if (!q) return;
          setText("");
          input.current?.blur();
          void navigate(`/search?${new URLSearchParams({ q }).toString()}`);
        }}
      >
        <label htmlFor="header-search" className="sr-only">
          Search this workspace
        </label>
        <div className="relative">
          <Search
            className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-3"
            aria-hidden
          />
          <Input
            ref={input}
            id="header-search"
            type="search"
            value={text}
            maxLength={200}
            placeholder="Search records, themes, PRDs"
            aria-keyshortcuts="Control+K Meta+K /"
            className="h-10 bg-card pr-16 pl-9 text-small"
            onChange={(e) => {
              setText(e.target.value);
            }}
          />
          <kbd
            aria-hidden
            className="pointer-events-none absolute top-1/2 right-2 -translate-y-1/2 rounded border border-hairline-strong px-1.5 text-caption text-ink-2"
          >
            Ctrl K
          </kbd>
        </div>
      </form>
      <Button asChild variant="ghost" size="icon" className="lg:hidden">
        <Link to="/search" aria-label="Search">
          <Search />
        </Link>
      </Button>
    </>
  );
}
