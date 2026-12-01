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
});
