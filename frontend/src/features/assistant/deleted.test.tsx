import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Quotes, Statements } from "@/features/assistant/AnswerCard";
import { quoteNumbers } from "@/features/assistant/format";
import type { ChatEvidence, ChatStatement } from "@/lib/api/types";

const evidence: ChatEvidence[] = [
  {
    code: "E1",
    record_id: null,
    text: "",
    source_type: "review",
    occurred_at: null,
    phrase: null,
    cited: true,
    deleted: true,
  },
  {
    code: "E2",
    record_id: "r2",
    text: "Search never finds my invoices.",
    source_type: "review",
    occurred_at: null,
    phrase: null,
    cited: true,
  },
];

const statements: ChatStatement[] = [
  {
    index: 0,
    text: "Customers cannot find invoices.",
    quote: null,
    citations: [
      { code: "E1", record_id: null },
      { code: "E2", record_id: "r2" },
    ],
    evidence_lost: true,
  },
];

describe("an answer citing a deleted record (IMP-89)", () => {
  it("keeps the citation as deleted, with no text and nothing to open", () => {
    render(
      <>
        <Statements statements={statements} numbers={quoteNumbers(evidence)} />
        <Quotes evidence={evidence} title="Quotes" />
      </>,
    );
    expect(screen.getByText("1 · Record deleted")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open quote 2" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Open quote 1" })).toBeNull();
    expect(screen.getAllByRole("button", { name: "Open record" })).toHaveLength(1);
    expect(screen.getByText(/Its text is no longer kept anywhere/)).toBeInTheDocument();
    expect(screen.getByText("Search never finds my invoices.")).toBeInTheDocument();
  });
});
