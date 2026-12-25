import type { DocumentDetailOut } from "@/lib/api/types";

export const DOC = "d0c00000-0000-4000-8000-000000000001";

export const doc: DocumentDetailOut = {
  id: DOC,
  title: "Reliable checkout",
  status: "draft",
  source_kind: "theme",
  source_title: "Checkout freezes during payment",
  source_in_current_run: true,
  current_version: 1,
  issues: 1,
  last_decision: null,
  created_at: "2026-12-04T10:00:00Z",
  updated_at: "2026-12-04T10:01:00Z",
  sections: [
    { key: "problem", title: "Problem", markdown: "- Checkout freezes when paying. [E1]" },
    { key: "evidence", title: "Evidence", markdown: "- The spinner never stops. [E1] [E9]" },
    { key: "users_affected", title: "Users affected", markdown: "Mobile customers." },
    { key: "goals", title: "Goals", markdown: "- Payments complete." },
    { key: "requirements", title: "Requirements", markdown: "- Fail with a reason." },
    { key: "success_metrics", title: "Success metrics", markdown: "- Fewer reports." },
    { key: "open_questions", title: "Open questions", markdown: "- Which cards fail?" },
  ],
  issues_list: [
    {
      id: "f1",
      section: "evidence",
      kind: "unknown_citation",
      detail: "[E9] names no evidence record",
    },
  ],
  evidence: [
    {
      code: "E1",
      record_id: "7f3c0000-0000-4000-8000-000000000000",
      text: "Checkout spins forever after I tap Pay. Email me at [EMAIL]",
      source_type: "review",
      occurred_at: "2026-10-02T00:00:00Z",
    },
  ],
  facts: ["Supporting records: 12 (reviews: 12)"],
  model: "qwen3:4b",
  prompt_version: "1.0.0",
  stories: [],
  stories_status: "none",
  stories_prompt_version: null,
  change_note: "Generated",
  decisions: [],
};
