import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import {
  apiError,
  healthyResponse,
  json,
  mockFetch,
  renderSignedIn,
  requestPath,
  signedInMe,
  workspaceId,
} from "@/test/utils";

const WS = `/api/v1/workspaces/${workspaceId}`;

const run = {
  id: "run-1",
  status: "succeeded",
  is_current: true,
  created_at: "2026-11-27T09:00:00Z",
  started_at: "2026-11-27T09:00:01Z",
  finished_at: "2026-11-27T09:02:00Z",
  job_id: "job-1",
  step: null,
  progress: null,
  config: {},
  report: {
    eligible: 40,
    embedded: 40,
    embedding_failed: 0,
    classified: 40,
    unclassified: 0,
    themes: 2,
    assigned: 30,
    requests: 1,
    request_records: 10,
    categories: { bug_report: 18, feature_request: 10 },
    steps: [],
  },
  error: null,
};

const status = {
  analysable_records: 40,
  records_since_last_run: 0,
  current_run: run,
  latest_run: run,
};

const weekly = [
  { week: "2026-W40", start: "2026-09-28", n: 3 },
  { week: "2026-W41", start: "2026-10-05", n: 5 },
];

const stats = {
  known_customers: 7,
  unknown_identity_records: 1,
  identity_coverage: 0.875,
  share: 0.2,
  sentiment: { negative: 8 },
  weekly,
  undated: 0,
  trend: "up",
};

const checkout = {
  ...stats,
  id: "theme-1",
  name: "Checkout freezes during payment",
  description: "Customers report checkout freezing when paying.",
  record_count: 8,
  pain_point: true,
  vocal_flag: false,
  categories: { bug_report: 8 },
  evidence: [
    {
      record_id: "7f3c0000-0000-4000-8000-000000000000",
      text: "Checkout spins forever after I tap Pay. Email me at [EMAIL]",
      occurred_at: "2026-10-02T00:00:00Z",
      rating: 1,
      source_type: "review",
      cited: true,
      phrase: "spins forever",
    },
  ],
};

const praise = {
  ...checkout,
  id: "theme-2",
  name: "Fast sync praised",
  description: null,
  record_count: 4,
  pain_point: false,
  trend: "flat",
  sentiment: { positive: 4 },
  categories: { praise: 4 },
  evidence: [],
};

const request = {
  ...stats,
  id: "req-1",
  title: "Add dark mode",
  record_count: 10,
  asks: [
    { ask: "Add dark mode", n: 7 },
    { ask: "Add night mode", n: 3 },
  ],
  low_confidence: 0,
  evidence: [],
};

const insights = {
  run_id: "run-1",
  run_finished_at: "2026-11-27T09:02:00Z",
  filters: { from: null, to: null, source_type: null },
  records_analysed: 40,
  themes: [checkout, praise],
  unassigned: 6,
  pain_points: 1,
  requests: [request],
  source_types: ["review", "ticket"],
  date_range: { from: "2026-10-01", to: "2026-10-27" },
};

const drawerRecordId = "7f3c0000-0000-4000-8000-000000000000";
/** API-27 for the record behind quote E-7f3c00. */
const drawerRecord = {
  id: drawerRecordId,
  source_type: "review",
  processed_text: "Checkout spins forever after I tap Pay. Email me at [EMAIL]",
  occurred_at: "2026-10-02T00:00:00Z",
  rating: 1,
  product_version: "4.2",
  customer_ref: "C-1a2b3c4d",
  identity_known: true,
  run_status: "classified",
  category: "bug_report",
  sentiment: "negative",
  sarcasm: false,
  confidence: 0.91,
  label_method: "classifier",
  theme_id: "theme-1",
  theme_name: "Checkout freezes during payment",
  cited_phrase: "spins forever",
  request_id: null,
  request_title: null,
  analysable: true,
  exclusion_reason: null,
  spam_status: "not_checked",
  spam_score: null,
  duplicate_of: null,
  near_duplicate_of: null,
  pii_counts: { EMAIL: 1 },
  import_job_id: "import-1",
  row_number: 42,
  source_record_id: "rev-0042",
  source_filename: "reviews.csv",
  raw_text: "Checkout spins forever after I tap Pay. Email me at jo@example.com",
};

describe("insights page (UI-11, UI-06)", () => {
  it("shows pain points, themes, trends, evidence and request groups from the API", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/analysis`]: () => json(status),
      [`${WS}/insights`]: () => json(insights),
    });
    await renderSignedIn("/insights");
    // The headline is a sentence built from the figures, not model output.
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "Checkout freezes during payment is the loudest pain point in your feedback.",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "8 records raise it, 20% of everything analysed. It is the only pain point.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("Feedback analysed")).toBeInTheDocument();
    expect(screen.getAllByText("Pain point").length).toBeGreaterThan(0);
    // The top theme's dossier is open: reach is known customers with identity coverage (CR-18).
    const dossier = screen.getByRole("tabpanel");
    expect(
      within(dossier).getByRole("heading", { name: "Checkout freezes during payment" }),
    ).toBeInTheDocument();
    expect(within(dossier).getByText(/88% identified/)).toBeInTheDocument();
    expect(within(dossier).getByText("Rising")).toBeInTheDocument();
    expect(dossier.querySelector("blockquote")?.textContent).toMatch(
      /Checkout spins forever after I tap Pay/,
    );
    expect(
      within(dossier).getByRole("button", { name: "Open record E-7f3c00" }),
    ).toBeInTheDocument();
    expect(
      within(dossier).getByText(/Customer review · .* personal data masked/),
    ).toBeInTheDocument();
    expect(within(dossier).getByText("Cited in the theme name")).toBeInTheDocument();
    // The phrase the model cited is highlighted, word for word.
    expect(dossier.querySelector("mark")?.textContent).toBe("spins forever");
    expect(screen.getByText("Unassigned: 6 records fit no theme")).toBeInTheDocument();
    expect(screen.getByText("Add dark mode")).toBeInTheDocument();
    expect(screen.getByText(/Also asked as: “Add night mode” \(3\)/)).toBeInTheDocument();
    expect(
      screen.getByRole("img", { name: /Weekly records for Checkout freezes during payment/ }),
    ).toBeInTheDocument();
    // Choosing another theme opens its dossier.
    await userEvent.click(screen.getByRole("tab", { name: /Fast sync praised/ }));
    expect(
      within(screen.getByRole("tabpanel")).getByRole("heading", { name: "Fast sync praised" }),
    ).toBeInTheDocument();
    expect(within(screen.getByRole("tabpanel")).getByText("Steady")).toBeInTheDocument();
  });

  it("moves through the theme list with the arrow keys", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/analysis`]: () => json(status),
      [`${WS}/insights`]: () => json(insights),
    });
    await renderSignedIn("/insights");
    const first = await screen.findByRole("tab", { name: /Checkout freezes during payment/ });
    expect(first).toHaveAttribute("aria-selected", "true");
    first.focus();
    await userEvent.keyboard("{ArrowDown}");
    const second = screen.getByRole("tab", { name: /Fast sync praised/ });
    expect(second).toHaveAttribute("aria-selected", "true");
    expect(second).toHaveFocus();
    await userEvent.keyboard("{Home}");
    expect(first).toHaveAttribute("aria-selected", "true");
  });

  it("ranks by known customers and keeps long request lists to the top ten", async () => {
    const many = Array.from({ length: 12 }, (_, i) => ({
      ...request,
      id: `req-${String(i)}`,
      title: `Request ${String(i)}`,
      known_customers: i,
      asks: [{ ask: `Request ${String(i)}`, n: 1 }],
    }));
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/analysis`]: () => json(status),
      [`${WS}/insights`]: () =>
        json({
          ...insights,
          themes: [praise, { ...checkout, known_customers: 2 }],
          requests: many,
        }),
    });
    await renderSignedIn("/insights");
    const themeList = await screen.findByRole("region", { name: "Pain points and themes" });
    const themes = within(themeList).getAllByRole("tab");
    // Fast sync (7 customers) outranks Checkout (2), whatever order the API used.
    expect(themes).toHaveLength(2);
    expect(themes[0]).toHaveTextContent("Fast sync praised");
    expect(themes[1]).toHaveTextContent("Checkout freezes during payment");
    // The dossier opens on the pain point the headline names, not simply the top row.
    expect(themes[1]).toHaveAttribute("aria-selected", "true");
    expect(
      within(screen.getByRole("tabpanel")).getByRole("heading", {
        name: "Checkout freezes during payment",
      }),
    ).toBeInTheDocument();
    const requestList = screen.getByRole("region", { name: "Feature requests" });
    expect(within(requestList).getAllByRole("heading", { level: 3 })[0]).toHaveTextContent(
      "Request 11",
    );
    expect(screen.queryByText("Request 1", { selector: "h3" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Show all 12 groups" }));
    expect(screen.getByText("Request 1", { selector: "h3" })).toBeInTheDocument();
  });

  it.each([
    ["the theme name did not cite it", null],
    ["the phrase is not in the text", "crashes on launch"],
  ])("marks nothing in the drawer when %s", async (_why, phrase) => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/analysis`]: () => json(status),
      [`${WS}/insights`]: () => json(insights),
      [`${WS}/feedback/${drawerRecordId}`]: () => json({ ...drawerRecord, cited_phrase: phrase }),
    });
    await renderSignedIn("/insights");
    await userEvent.click(await screen.findByRole("button", { name: "Open record E-7f3c00" }));
    const drawer = await screen.findByRole("dialog", { name: "Feedback record" });
    expect(await within(drawer).findByText("reviews.csv")).toBeInTheDocument();
    expect(within(drawer).getByRole("figure").querySelector("mark")).toBeNull();
    expect(within(drawer).queryByText("Cited in the theme name")).toBeNull();
  });

  it("opens the record behind a quote in the evidence drawer (API-27)", async () => {
    const recordId = drawerRecordId;
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/analysis`]: () => json(status),
      [`${WS}/insights`]: () => json(insights),
      [`${WS}/feedback/${recordId}`]: () => json(drawerRecord),
    });
    await renderSignedIn("/insights");
    await userEvent.click(await screen.findByRole("button", { name: "Open record E-7f3c00" }));
    const drawer = await screen.findByRole("dialog", { name: "Feedback record" });
    expect(await within(drawer).findByText("reviews.csv")).toBeInTheDocument();
    expect(within(drawer).getByText("42")).toBeInTheDocument();
    expect(within(drawer).getByText("Bug reports")).toBeInTheDocument();
    expect(within(drawer).getByText("91%")).toBeInTheDocument();
    // IMP-55: a fast-classifier label is never presented as the AI model's
    expect(within(drawer).getByText("Fast classifier, from labelled examples")).toBeInTheDocument();
    expect(within(drawer).queryByText("Local AI model")).toBeNull();
    expect(within(drawer).getByText("Email addresses: 1")).toBeInTheDocument();
    expect(within(drawer).getByText("Original text (Owners only)")).toBeInTheDocument();
    // The phrase the theme name cites is marked in the record, as in the quote cards.
    expect(within(drawer).getByRole("figure").querySelector("mark")?.textContent).toBe(
      "spins forever",
    );
    expect(within(drawer).getByText("Cited in the theme name")).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(([u]) => requestPath(u) === `${WS}/feedback/${recordId}`),
    ).toBe(true);
    await userEvent.click(within(drawer).getByRole("button", { name: "Close" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
  });

  it("never shows a small share as 0%", async () => {
    const { percent } = await import("@/features/insights/format");
    expect(percent(0.004)).toBe("0.4%");
    expect(percent(0.13)).toBe("13%");
    expect(percent(0)).toBe("0%");
  });

  it("sends the filters to the API and says when nothing matches", async () => {
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/analysis`]: () => json(status),
      [`${WS}/insights`]: () => json(insights),
    });
    await renderSignedIn("/insights");
    await screen.findByRole("tab", { name: /Checkout freezes during payment/ });
    // Next responses: nothing matches the ticket source.
    fetchMock.mockImplementation((input: RequestInfo | URL) => {
      const path = requestPath(input);
      if (path === `${WS}/insights`) {
        return Promise.resolve(
          json({
            ...insights,
            records_analysed: 0,
            themes: [],
            requests: [],
            unassigned: 0,
            pain_points: 0,
          }),
        );
      }
      if (path === `${WS}/analysis`) return Promise.resolve(json(status));
      return Promise.resolve(json(healthyResponse));
    });
    await userEvent.selectOptions(screen.getByLabelText("Source"), "ticket");
    await userEvent.click(screen.getByLabelText("Pain points only"));
    expect(await screen.findByText("No feedback matches these filters.")).toBeInTheDocument();
    const urls = fetchMock.mock.calls
      .map(([u]) => (typeof u === "string" ? u : ""))
      .filter((u) => u.includes("/insights?"));
    expect(urls.at(-1)).toContain("source_type=ticket");
    expect(urls.at(-1)).toContain("pain_points_only=true");
    await userEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    await waitFor(() => {
      expect(screen.getByLabelText("Source")).toHaveValue("");
    });
  });

  it("loads more evidence for a theme on request", async () => {
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/analysis`]: () => json(status),
      [`${WS}/insights`]: () => json(insights),
      [`${WS}/themes/theme-1`]: () =>
        json({
          ...checkout,
          evidence: [
            ...checkout.evidence,
            {
              ...checkout.evidence[0],
              record_id: "81d20000-0000-4000-8000-000000000000",
              text: "Payment page hangs",
              cited: false,
              phrase: "spins forever", // not in this text, so it is never highlighted
            },
          ],
        }),
    });
    await renderSignedIn("/insights");
    // The record count is a citation: it opens the evidence behind it.
    await userEvent.click(await screen.findByRole("button", { name: "8 records" }));
    expect(await screen.findByText(/Payment page hangs/)).toBeInTheDocument();
    expect(
      screen
        .getByText(/Payment page hangs/)
        .closest("figure")
        ?.querySelector("mark"),
    ).toBeNull();
    expect(screen.getByRole("heading", { name: "More evidence" })).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([u]) => requestPath(u) === `${WS}/themes/theme-1`)).toBe(
      true,
    );
  });

  it("offers date filters only when the analysed feedback has dates", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/analysis`]: () => json(status),
      [`${WS}/insights`]: () => json(insights),
    });
    const { unmount } = await renderSignedIn("/insights");
    await screen.findByRole("tab", { name: /Checkout freezes during payment/ });
    expect(screen.getByLabelText("From")).toBeInTheDocument();
    expect(screen.getByLabelText("To")).toBeInTheDocument();
    unmount();

    // The same analysis without any dates (the Zenodo evaluation set has none).
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/analysis`]: () => json(status),
      [`${WS}/insights`]: () =>
        json({
          ...insights,
          date_range: { from: null, to: null },
          themes: insights.themes.map((t) => ({ ...t, weekly: [], trend: "undated" })),
          requests: insights.requests.map((r) => ({ ...r, weekly: [], trend: "undated" })),
        }),
    });
    await renderSignedIn("/insights");
    await screen.findByRole("tab", { name: /Checkout freezes during payment/ });
    // Without dates there is no trend: never "Steady", and the empty chart says why.
    expect(
      screen.getByText("These records carry no dates, so there is no trend to draw."),
    ).toBeInTheDocument();
    expect(screen.getByText("No dates")).toBeInTheDocument(); // the request row
    expect(screen.queryByText("Steady")).toBeNull();
    expect(screen.queryByLabelText("From")).toBeNull();
    expect(screen.queryByLabelText("To")).toBeNull();
    expect(screen.getByLabelText("Source")).toBeInTheDocument();
    expect(screen.getByLabelText("Pain points only")).toBeInTheDocument();
  });

  it("shows the server's error with its reference", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/analysis`]: () => json(status),
      [`${WS}/insights`]: () =>
        apiError(503, "database_unavailable", "The database is not reachable."),
    });
    await renderSignedIn("/insights");
    expect(await screen.findByText("Insights could not load")).toBeInTheDocument();
    expect(screen.getByText("The database is not reachable.")).toBeInTheDocument();
  });

  it("summarises the analysis on the dashboard with real counts", async () => {
    const report = {
      received: 45,
      imported: 42,
      rejected: 1,
      duplicates: 2,
      filtered: {},
      failed: 0,
      reconciled: true,
      flags: {},
      pii_masked: { EMAIL: 3, PERSON: 2 },
      date_range: { from: null, to: null },
      not_checked: [],
    };
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      "/api/v1/health/model-runtime": () =>
        json({
          status: "ok",
          latency_ms: 4,
          ollama_version: "0.40.4",
          models: { "qwen3:4b": true, "qwen3-embedding:0.6b": true },
          detail: null,
        }),
      [`${WS}/analysis`]: () => json(status),
      [`${WS}/insights`]: () => json(insights),
      [`${WS}/imports`]: () =>
        json({
          items: [
            {
              id: "import-1",
              source_type: "review",
              status: "completed",
              original_filename: "reviews.csv",
              source_file_id: "file-1",
              submitted_by: "u",
              created_at: "2026-11-27T08:00:00Z",
              started_at: "2026-11-27T08:00:01Z",
              finished_at: "2026-11-27T08:01:00Z",
              job_id: "job-0",
              progress: null,
              error: null,
              report,
            },
            {
              // A usage-metrics import is not feedback: the pipeline leaves it out.
              id: "import-2",
              source_type: "metrics",
              status: "completed",
              original_filename: "metrics.csv",
              source_file_id: "file-2",
              submitted_by: "u",
              created_at: "2026-11-28T08:00:00Z",
              started_at: "2026-11-28T08:00:01Z",
              finished_at: "2026-11-28T08:00:03Z",
              job_id: "job-1",
              progress: null,
              error: null,
              report: { ...report, received: 20, imported: 20 },
            },
          ],
          next_cursor: null,
        }),
    });
    await renderSignedIn("/");
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", {
        name: "Checkout freezes during payment is the loudest pain point in your feedback.",
      }),
    ).toBeInTheDocument();
    const pipeline = screen.getByRole("region", { name: "From raw feedback to decisions" });
    // Each step has its own figure: rows received, records kept, what the analysis found.
    expect(within(pipeline).getByText("45")).toBeInTheDocument();
    expect(within(pipeline).getByText("rows received from 1 import")).toBeInTheDocument();
    expect(within(pipeline).getByText("42")).toBeInTheDocument();
    expect(within(pipeline).getByText("3 set aside · 5 masked")).toBeInTheDocument();
    expect(within(pipeline).getByText("2 themes")).toBeInTheDocument();
    expect(within(pipeline).getByText("1 pain point · 1 request group")).toBeInTheDocument();
    expect(within(pipeline).queryByText("40")).toBeNull(); // records analysed is not repeated
    // Decide: the ranked priorities (1 pain point + 1 request group), linked to Priorities.
    expect(within(pipeline).getByText("2 priorities")).toBeInTheDocument();
    expect(
      within(pipeline).getByRole("link", { name: "Ranked and scored, with PRDs and a roadmap" }),
    ).toHaveAttribute("href", "/priorities");
    expect(within(pipeline).queryByText("Coming next")).toBeNull();
    const pains = screen.getByRole("region", { name: "Top pain points" });
    expect(within(pains).getByText(/Checkout spins forever/)).toBeInTheDocument();
    expect(within(pains).getByText(/This is the only pain point/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Imported reviews.csv" })).toHaveAttribute(
      "href",
      "/imports/import-1",
    );
    const privacy = screen.getByRole("region", { name: "Private by design" });
    expect(
      await within(privacy).findByText(/Analysis uses qwen3:4b through Ollama/),
    ).toBeInTheDocument();
  });

  it("keeps the welcome and setup steps until an analysis has succeeded", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/analysis`]: () =>
        json({
          analysable_records: 0,
          records_since_last_run: 0,
          current_run: null,
          latest_run: null,
        }),
    });
    await renderSignedIn("/");
    expect(await screen.findByText("Get started")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /Welcome to/ })).toBeInTheDocument();
    expect(screen.queryByText("Feedback analysed")).toBeNull();
  });
});

describe("feedback and usage on Insights (IMP-74, FR-DSH-08)", () => {
  it("says when no behaviour data exists", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/analysis`]: () => json(status),
      [`${WS}/insights`]: () => json(insights),
      [`${WS}/insights/conflicts`]: () =>
        json({
          behaviour_data: false,
          message: "No behaviour data exists in this workspace: import product metrics first.",
          items: [],
        }),
    });
    await renderSignedIn("/insights");
    const panel = await screen.findByRole("region", { name: "Feedback and usage" });
    expect(await within(panel).findByText(/No behaviour data exists/)).toBeVisible();
    expect(within(panel).getByRole("link", { name: "Import metrics" })).toHaveAttribute(
      "href",
      "/imports",
    );
  });
});

describe("one import's view (IMP-83)", () => {
  const scopes = [
    {
      id: "imp-2",
      original_filename: "march.csv",
      source_type: "review",
      created_at: "2026-12-01T10:00:00Z",
      records: 6,
    },
    {
      id: "imp-1",
      original_filename: "reviews.csv",
      source_type: "review",
      created_at: "2026-11-01T10:00:00Z",
      records: 34,
    },
  ];

  it("limits every figure to the chosen import and keeps it in the address", async () => {
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/analysis`]: () => json(status),
      [`${WS}/insights`]: () => json(insights),
      [`${WS}/insights/imports`]: () => json(scopes),
    });
    await renderSignedIn("/insights");
    const select = await screen.findByLabelText("Import");
    expect(
      within(select).getByRole("option", { name: /march\.csv · .* · 6 records/ }),
    ).toBeTruthy();
    await userEvent.selectOptions(select, "imp-2");
    await waitFor(() => {
      const urls = fetchMock.mock.calls
        .map(([u]) => (typeof u === "string" ? u : ""))
        .filter((u) => u.includes("/insights?"));
      expect(urls.at(-1)).toContain("import_id=imp-2");
    });
    await userEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    await waitFor(() => {
      expect(screen.getByLabelText("Import")).toHaveValue("");
    });
  });

  it("opens on the import a link names (?import=)", async () => {
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/analysis`]: () => json(status),
      [`${WS}/insights`]: () => json(insights),
      [`${WS}/insights/imports`]: () => json(scopes),
    });
    await renderSignedIn("/insights?import=imp-1");
    await waitFor(() => {
      expect(screen.getByLabelText("Import")).toHaveValue("imp-1");
    });
    const urls = fetchMock.mock.calls
      .map(([u]) => (typeof u === "string" ? u : ""))
      .filter((u) => u.includes("/insights?"));
    // The page's own unfiltered check stays; the view itself asks for the import.
    expect(urls.some((u) => u.includes("import_id=imp-1"))).toBe(true);
  });
});

describe("deleting a record from the drawer (IMP-89)", () => {
  const impact = {
    records: 1,
    analysed: 1,
    themes: 1,
    request_groups: 0,
    documents: 0,
    milestones: 0,
    answers: 2,
    human_labels: 1,
    files: 1,
    theme_names: 1,
    group_names: 1,
  };

  it("shows an Owner the impact, then deletes and closes the drawer", async () => {
    const recordId = drawerRecordId;
    let deleted = false;
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/analysis`]: () => json(status),
      // After the delete the page refreshes; a slow refresh must not keep the drawer open.
      [`${WS}/insights`]: () =>
        deleted
          ? new Promise<Response>(() => {
              /* never settles */
            })
          : json(insights),
      [`${WS}/feedback/${recordId}`]: (_path, init) => {
        if (init?.method !== "DELETE") return json(drawerRecord);
        deleted = true;
        return json({ record_id: recordId, deleted: 1 });
      },
      [`${WS}/feedback/${recordId}/deletion-impact`]: () => json(impact),
    });
    await renderSignedIn("/insights");
    await userEvent.click(await screen.findByRole("button", { name: "Open record E-7f3c00" }));
    const drawer = await screen.findByRole("dialog", { name: "Feedback record" });
    await userEvent.click(
      await within(drawer).findByRole("button", { name: "Delete this record" }),
    );
    expect(await within(drawer).findByText("1 feedback record deleted")).toBeInTheDocument();
    expect(within(drawer).getByText("1 reviewed label deleted")).toBeInTheDocument();
    expect(within(drawer).getByText(/Cited in 2 Assistant answers/)).toBeInTheDocument();
    expect(within(drawer).getByText(/Its row is cut out of the uploaded file/)).toBeInTheDocument();
    expect(
      within(drawer).getByText(/1 theme name cites this record: it reads "Theme N, renaming/),
    ).toBeInTheDocument();
    expect(
      within(drawer).getByText(/1 request group is titled with this record's words/),
    ).toBeInTheDocument();
    expect(within(drawer).getByText(/never the deleted text/)).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "DELETE")).toBe(false);
    await userEvent.click(within(drawer).getByRole("button", { name: "Delete permanently" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    const call = fetchMock.mock.calls.find(([, init]) => init?.method === "DELETE");
    expect(requestPath(call?.[0] ?? "")).toBe(`${WS}/feedback/${recordId}`);
  });

  it("offers no delete to a Viewer", async () => {
    const recordId = drawerRecordId;
    mockFetch({
      "/api/v1/auth/me": () =>
        json({ ...signedInMe, memberships: [{ ...signedInMe.memberships[0], role: "viewer" }] }),
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/analysis`]: () => json(status),
      [`${WS}/insights`]: () => json(insights),
      [`${WS}/feedback/${recordId}`]: () => json(drawerRecord),
    });
    await renderSignedIn("/insights");
    await userEvent.click(await screen.findByRole("button", { name: "Open record E-7f3c00" }));
    const drawer = await screen.findByRole("dialog", { name: "Feedback record" });
    expect(await within(drawer).findByText("reviews.csv")).toBeInTheDocument();
    expect(within(drawer).queryByRole("button", { name: "Delete this record" })).toBeNull();
  });
});
