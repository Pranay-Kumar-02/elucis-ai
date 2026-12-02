import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { withHighlight } from "@/components/evidence/highlight";

describe("withHighlight", () => {
  it("marks the cited phrase, whatever its case", () => {
    const { container } = render(
      <p>{withHighlight("The export keeps failing", "keeps FAILING")}</p>,
    );
    expect(container.querySelector("mark")?.textContent).toBe("keeps failing");
    expect(container.textContent).toBe("The export keeps failing");
  });

  it("never invents a highlight when there is no phrase or it is not in the text", () => {
    for (const phrase of [undefined, null, "", "crashes"]) {
      const { container } = render(<p>{withHighlight("The export keeps failing", phrase)}</p>);
      expect(container.querySelector("mark")).toBeNull();
    }
  });

  it("does not highlight a phrase that is the whole quote or at least 80% of it", () => {
    const whole = render(<p>{withHighlight("Very easy to use.", "Very easy to use.")}</p>);
    expect(whole.container.querySelector("mark")).toBeNull();
    // 20 characters of a 25-character quote: exactly 80%, so no highlight.
    const text = "abcdefghijklmnopqrst uvwx";
    const eighty = render(<p>{withHighlight(text, "abcdefghijklmnopqrst")}</p>);
    expect(eighty.container.querySelector("mark")).toBeNull();
    // 19 characters (76%) still marks the phrase.
    const below = render(<p>{withHighlight(text, "abcdefghijklmnopqrs")}</p>);
    expect(below.container.querySelector("mark")?.textContent).toBe("abcdefghijklmnopqrs");
  });
});
