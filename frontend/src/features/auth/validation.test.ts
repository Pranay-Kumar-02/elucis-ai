import { describe, expect, it } from "vitest";

import { emailProblem } from "@/features/auth/validation";

describe("emailProblem", () => {
  it("asks for a missing address and rejects obvious typos", () => {
    expect(emailProblem("  ")).toBe("Enter your email address.");
    expect(emailProblem("pm.example.com")).toMatch(/like name@company\.com/);
    expect(emailProblem("pm @example.com")).toMatch(/like/);
  });

  it("leaves real checks to the server", () => {
    expect(emailProblem("pm@example.test")).toBeNull();
  });
});
