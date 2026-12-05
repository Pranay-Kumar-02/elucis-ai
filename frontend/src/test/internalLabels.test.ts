import { describe, expect, it } from "vitest";

import { findInternalLabel } from "@/test/internalLabels";

describe("internal label guard", () => {
  it.each([
    ["Built by Group 7", "Group 7"],
    ["built by group12 for review", "group12"],
    ["Project Q-9-3 dashboard", "Q-9-3"],
    ["Batch of the spring cohort", "Batch"],
    ["An internship project", "internship"],
    ["Elucis AIGroup 3", "Group 3"],
    ["Development build 0.1", "Development build"],
    ["Milestone 2 review", "Milestone"],
  ])("fails on the planted label in %j", (text, found) => {
    expect(findInternalLabel(text)).toBe(found);
  });

  it("fails when a planted label is rendered on a page", () => {
    document.body.innerHTML = "<main><h1>Elucis AI</h1><footer>Group 4 · T-1-2</footer></main>";
    expect(findInternalLabel(document.body.textContent)).toBe("Group 4");
    document.body.innerHTML = "";
  });

  it("passes product text, including ordinary numbers and words", () => {
    for (const text of [
      "Welcome to Elucis AI",
      "Group requests by theme",
      "Request groups 64 · 2,341 asks, grouped",
      "Import 10,000 records in batches",
      "Internal error: try again",
      "CP-02 classifies feedback; RICE-4 ranking",
    ]) {
      expect(findInternalLabel(text)).toBeNull();
    }
  });
});
