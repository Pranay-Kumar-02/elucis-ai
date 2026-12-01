import { describe, expect, it } from "vitest";

import { cn } from "@/lib/utils";

describe("cn", () => {
  it("keeps a type-scale size next to a text colour", () => {
    expect(cn("text-page font-semibold", "text-success")).toBe(
      "text-page font-semibold text-success",
    );
  });

  it("lets a later size override an earlier one", () => {
    expect(cn("text-body", "text-caption")).toBe("text-caption");
    expect(cn("text-sm", "text-small")).toBe("text-small");
  });

  it("treats the Evidence Room sizes as sizes and its inks as colours", () => {
    expect(cn("font-serif text-voice", "text-ink-2")).toBe("font-serif text-voice text-ink-2");
    expect(cn("text-body", "text-voice-sm")).toBe("text-voice-sm");
    expect(cn("text-stat", "text-ember")).toBe("text-stat text-ember");
  });
});
