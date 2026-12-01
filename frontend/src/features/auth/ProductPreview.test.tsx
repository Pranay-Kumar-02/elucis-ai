import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ProductPreview } from "@/features/auth/ProductPreview";

describe("ProductPreview", () => {
  it("is labelled as an illustration, with its highlight and three ranked rows", () => {
    const { container } = render(<ProductPreview />);
    const figure = screen.getByRole("figure", {
      name: "Illustrative example of the Insights page",
    });
    expect(within(figure).getByText("Illustrative example")).toBeInTheDocument();
    expect(within(figure).getAllByRole("listitem")).toHaveLength(3);
    expect(container.querySelector("mark")?.textContent).toBe("the payment just kept spinning");
  });

  it("offers no controls: it is a picture, not a working page", () => {
    render(<ProductPreview />);
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.queryByRole("link")).toBeNull();
  });
});
