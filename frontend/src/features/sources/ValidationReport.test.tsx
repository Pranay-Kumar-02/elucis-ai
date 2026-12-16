import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { ValidationReportOut } from "@/lib/api/types";

import { ValidationReport } from "./ValidationReport";

const report = (valid: number) =>
  ({
    file: { detected_format: "csv" },
    source_type: "review",
    column_mapping: { text: "review" },
    date_order: null,
    summary: {
      received: valid,
      valid,
      rejected: 0,
      rejected_by_code: {},
      flags_by_code: {},
      reconciled: true,
    },
    warnings: [],
    errors: [],
    errors_truncated: false,
    sample_records: [],
  }) as unknown as ValidationReportOut;

describe("validation report", () => {
  it("says a file with only a header has nothing to import, not that it has no problems", () => {
    render(<ValidationReport report={report(0)} />);
    expect(screen.getByText("The file has no records to import.")).toBeInTheDocument();
    expect(screen.queryByText("No problems found.")).toBeNull();
  });

  it("says no problems were found when every row is ready", () => {
    render(<ValidationReport report={report(3)} />);
    expect(screen.getByText("No problems found.")).toBeInTheDocument();
  });
});
