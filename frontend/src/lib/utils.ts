import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

/** The type scale in styles/index.css: these are font sizes, not text colours. */
export const TYPE_SCALE = [
  "caption",
  "small",
  "body",
  "heading",
  "section",
  "title",
  "page",
  "display",
  "hero",
  "stat",
  "voice",
  "voice-sm",
];

const twMerge = extendTailwindMerge({
  extend: { classGroups: { "font-size": [{ text: TYPE_SCALE }] } },
});

/** Merge class names, letting later Tailwind utilities override earlier ones. */
export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

/** "smooth" scrolling unless the person asked for reduced motion (CSS cannot reach JS scrolls). */
export function scrollBehavior(): ScrollBehavior {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
}
