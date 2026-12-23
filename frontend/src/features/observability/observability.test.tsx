import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import {
  apiError,
  healthyResponse,
  json,
  mockFetch,
  renderSignedIn,
  signedInMe,
  workspaceId,
} from "@/test/utils";

const WS = `/api/v1/workspaces/${workspaceId}`;
const RECORD = "3f2a9c1e-4b5d-4e6f-8a7b-9c0d1e2f3a4b";

const run = {
  id: "run-1",
  status: "succeeded",
  is_current: true,
  created_at: "2026-12-22T09:00:00Z",
  started_at: "2026-12-22T09:00:00Z",
  finished_at: "2026-12-22T09:06:00Z",
  job_id: "job-1",
  step: null,
  progress: null,
  config: {},
  report: null,
  error: null,
  stages: [
    {
      name: "embed",
      status: "done",
      started_at: "2026-12-22T09:00:00Z",
      finished_at: "2026-12-22T09:01:00Z",
      attempt: 1,
      counts: { embedded: 1585 },
      error: null,
    },
    {
      name: "classify",
      status: "done",
      started_at: "2026-12-22T09:01:00Z",
      finished_at: "2026-12-22T09:05:00Z",
      attempt: 1,
      counts: { labelled: 1585 },
      error: null,
    },
  ],
  tokens: { calls: 136, prompt_tokens: 120086, output_tokens: 28316, uncounted: 0, parts: {} },
};

const overview = {
  window: "7d",
  since: "2026-12-15T09:00:00Z",
  checked_at: "2026-12-22T10:00:00Z",
  health: {
    database: { status: "ok", latency_ms: 4, detail: null },
    model_runtime: { status: "unavailable", latency_ms: 2000, detail: "not reachable" },
    worker: { status: "ok", latency_ms: 3, detail: "idle, no jobs waiting" },
  },
  queue: { rows: [], waiting: 0, running: 0, oldest_wait_seconds: null },
  runs: [run],
  job_counts: { succeeded: 4, failed: 1 },
  errors: [
    {
      job_id: "job-9",
      job_type: "analysis",
      status: "failed",
      error: "OllamaUnavailable",
      attempts: 3,
      max_attempts: 3,
      at: "2026-12-21T08:00:00Z",
      run_id: "run-0",
      import_id: null,
      stage: "classify",
      stage_error: "The local AI model stopped responding.",
    },
  ],
  models: [
    {
      call_id: "CP-02",
      model_tag: "qwen3:4b",
      provider: "ollama",
      calls: 80,
      failed: 2,
      p50_ms: 2100,
      p95_ms: 4800,
      max_ms: 6100,
      prompt_tokens: 90000,
      output_tokens: 20000,
    },
  ],
};

const logs = {
  since: "2026-12-22T08:00:00Z",
  capacity: 5000,
  lines: [
    {
      ts: "2026-12-22T09:59:00Z",
      level: "info",
      logger: "elucis.access",
      message: `GET ${WS}/insights 200`,
      request_id: "01JFQ8Z0000000000000ABCDEF",
      job_id: null,
      fields: { duration_ms: 31.5 },
    },
  ],
  routes: [
    {
      route: "GET /api/v1/workspaces/{id}/insights",
      requests: 12,
      errors: 0,
      p50_ms: 30,
      p95_ms: 52,
    },
  ],
};

const lineage = {
  record: {
    id: RECORD,
    source_type: "review",
    processed_text: "Export to CSV times out for [PERSON].",
    occurred_at: null,
    rating: 2,
    product_version: null,
    customer_ref: "C-1a2b",
    identity_known: true,
    run_status: "classified",
    category: "bug",
    sentiment: "negative",
    sarcasm: false,
    confidence: 0.91,
    label_method: "llm",
    theme_id: "theme-1",
    theme_name: "Slow CSV export",
    request_id: null,
    request_title: null,
    analysable: true,
    exclusion_reason: null,
    spam_status: "clean",
    spam_score: 0,
    duplicate_of: null,
    near_duplicate_of: null,
    pii_counts: { PERSON: 1 },
    import_job_id: "imp-1",
    row_number: 42,
    source_record_id: null,
    source_filename: "reviews.csv",
    raw_text: null,
  },
  stage: "analysable",
  import_status: "completed",
  import_created_at: "2026-12-20T09:00:00Z",
  run_id: "run-1",
  run_finished_at: "2026-12-22T09:06:00Z",
  labelled_by: [
    {
      call_id: "CP-02",
      prompt_version: "1.1.0",
      model_tag: "qwen3:4b",
      provider: "ollama",
      calls: 80,
    },
  ],
  theme_source: "cluster",
  theme_probability: 0.84,
};

function handlers(extra: Record<string, () => Response | Promise<Response>> = {}) {
  return {
    "/api/v1/health": () => json(healthyResponse),
    [`${WS}/observability`]: () => json(overview),
    [`${WS}/observability/logs`]: () => json(logs),
    ...extra,
  };
}

describe("observability (IMP-85)", () => {
  it("shows health, runs, errors, model latency and logs to an Owner", async () => {
    const fetchMock = mockFetch(handlers());
    await renderSignedIn("/settings/observability");
    expect(await screen.findByRole("heading", { name: "Analysis runs" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Observability" })).toBeInTheDocument();
    expect(screen.getByText("not reachable")).toBeInTheDocument();
    expect(screen.getByText(/slowest: Classify, 4 min 00 s/)).toBeInTheDocument();
    const errors = screen.getByRole("table", { name: "Failed and retrying jobs" });
    expect(within(errors).getByText("The local AI model stopped responding.")).toBeInTheDocument();
    expect(within(errors).getByText("OllamaUnavailable")).toBeInTheDocument();
    const models = screen.getByRole("table", { name: "Model latency by call" });
    expect(within(models).getByText("4,800 ms")).toBeInTheDocument();
    expect(
      await screen.findByRole("table", { name: "Log lines, newest first" }),
    ).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "00ABCDEF: show only this request" }));
    await waitFor(() => {
      const urls = fetchMock.mock.calls.map(([u]) => u as string);
      expect(urls.some((u) => u.includes("request_id=01JFQ8Z0000000000000ABCDEF"))).toBe(true);
    });

    await userEvent.selectOptions(screen.getByLabelText("Period"), "24h");
    await waitFor(() => {
      const urls = fetchMock.mock.calls.map(([u]) => u as string);
      expect(urls.some((u) => u.includes("/observability?window=24h"))).toBe(true);
    });
  });

  it("traces a record from the URL and explains an unknown ID", async () => {
    mockFetch(
      handlers({
        [`${WS}/observability/lineage/${RECORD}`]: () => json(lineage),
        [`${WS}/observability/lineage/00000000-0000-4000-8000-000000000000`]: () =>
          apiError(404, "not_found", "The feedback record was not found."),
      }),
    );
    await renderSignedIn(`/settings/observability?record=${RECORD}`);
    const steps = await screen.findByRole("list", { name: "Record lineage" });
    expect(within(steps).getByText(/reviews\.csv, row 42/)).toBeInTheDocument();
    expect(
      within(steps).getByText(/by the local model \(qwen3:4b, CP-02 1\.1\.0\)/),
    ).toBeInTheDocument();
    expect(within(steps).getByRole("link", { name: "Slow CSV export" })).toHaveAttribute(
      "href",
      "/themes?theme=theme-1",
    );

    const input = screen.getByLabelText("Record ID");
    await userEvent.clear(input);
    await userEvent.type(input, "not-an-id");
    await userEvent.click(screen.getByRole("button", { name: "Trace" }));
    expect(screen.getByText(/Enter a full record ID/)).toBeInTheDocument();
    expect(input).toHaveAttribute("aria-invalid", "true");

    await userEvent.clear(input);
    await userEvent.type(input, "00000000-0000-4000-8000-000000000000");
    await userEvent.click(screen.getByRole("button", { name: "Trace" }));
    expect(
      await screen.findByText("No record with this ID in this workspace."),
    ).toBeInTheDocument();
  });

  it("hides the tab from Editors and never calls the API for them", async () => {
    const fetchMock = mockFetch({
      ...handlers(),
      "/api/v1/auth/me": () =>
        json({
          ...signedInMe,
          memberships: [
            { workspace_id: workspaceId, workspace_name: "Checkout app", role: "editor" },
          ],
        }),
    });
    await renderSignedIn("/settings/observability");
    expect(await screen.findByText("Owners only")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Observability" })).toBeNull();
    const urls = fetchMock.mock.calls.map(([u]) => u as string);
    expect(urls.some((u) => u.includes("/observability"))).toBe(false);
  });

  it("shows the model error state with a retry", async () => {
    mockFetch(
      handlers({
        [`${WS}/observability`]: () =>
          apiError(500, "internal_error", "An unexpected error occurred."),
      }),
    );
    await renderSignedIn("/settings/observability");
    expect(await screen.findByText("Observability could not load")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Try again|Retry/ })).toBeInTheDocument();
    // The panels below still show once the overview has answered, even with an error.
    expect(await screen.findByRole("region", { name: "Logs" })).toBeInTheDocument();
  });

  it("shows the panels below only once the overview has answered, so nothing jumps", async () => {
    let answer: (r: Response) => void = () => undefined;
    mockFetch(
      handlers({
        [`${WS}/observability`]: () =>
          new Promise<Response>((resolve) => {
            answer = resolve;
          }),
      }),
    );
    await renderSignedIn("/settings/observability");
    expect(await screen.findByLabelText("Loading observability")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Logs" })).toBeNull();
    answer(json(overview));
    expect(await screen.findByRole("region", { name: "Logs" })).toBeInTheDocument();
  });
});
