import { Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

const isTyping = (el: EventTarget | null) =>
  el instanceof HTMLElement &&
  (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName));

/**
 * The search box in the top bar (IMP-88). Enter opens `/search?q=`; "/" focuses it from
 * anywhere that is not a text field. On small screens it is an icon that opens the page.
 */
export function HeaderSearch() {
  const navigate = useNavigate();
  const location = useLocation();
  const [text, setText] = useState("");
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "/" || e.metaKey || e.ctrlKey || e.altKey || isTyping(e.target)) return;
      if (!input.current?.offsetParent) return; // hidden on small screens
      e.preventDefault();
      input.current.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
    };
  }, []);

  if (location.pathname === "/search") return null; // the page has its own box

  return (
    <>
      <form
        role="search"
        className="hidden lg:block"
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
        <div className="relative w-64">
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
            placeholder="Search"
            aria-keyshortcuts="/"
            className="h-9 pr-8 pl-9"
            onChange={(e) => {
              setText(e.target.value);
            }}
          />
          <kbd
            aria-hidden
            className="pointer-events-none absolute top-1/2 right-2 -translate-y-1/2 rounded border border-hairline px-1.5 text-caption text-ink-3"
          >
            /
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
