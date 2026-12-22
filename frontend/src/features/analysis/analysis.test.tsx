import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeAll, describe, expect, it } from "vitest";

import { formatRemaining } from "@/features/analysis/queries";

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

// The Dashboard route is lazy-loaded. Load its code once here, outside any test's timeout:
// with every test file running in parallel, a cold transform can take over 5 s.
beforeAll(async () => {
  await import("@/features/dashboard/DashboardPage");
}, 30_000);

const STATUS = `/api/v1/workspaces/${workspaceId}/analysis`;
const RUNS = `/api/v1/workspaces/${workspaceId}/analysis-runs`;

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
    eligible: 120,
    embedded: 118,
    embedding_failed: 2,
    classified: 116,
    by_classifier: 70,
    unclassified: 2,
    themes: 7,
    assigned: 101,
    requests: 5,
    request_records: 40,
    categories: { bug_report: 60, feature_request: 40, praise: 16 },
    steps: ["embed", "classify", "cluster", "stats", "name"],
  },
  error: null,
};

describe("analysis panel (UI-05)", () => {
  it("asks for data first when nothing is analysable", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [STATUS]: () =>
        json({
          analysable_records: 0,
          records_since_last_run: 0,
          current_run: null,
          latest_run: null,
        }),
    });
    await renderSignedIn("/");
    // Importing is the next step; the analysis step waits and offers no run button.
    expect(
      await screen.findByRole("link", { name: "Import feedback" }, { timeout: 5000 }),
    ).toHaveAttribute("href", "/imports");
    expect(screen.getByLabelText("Next step")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Run analysis" })).toBeNull();
  });

  it("starts a run with an idempotency key and shows its progress", async () => {
    let started = false;
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [STATUS]: () =>
        json({
          analysable_records: 120,
          records_since_last_run: started ? 0 : 120,
          current_run: null,
          latest_run: started
            ? {
                ...run,
                status: "running",
                is_current: false,
                step: "embed",
                progress: { step: "embed", done: 64, total: 120, base: 0 },
                remaining_seconds: null,
                report: null,
                finished_at: null,
              }
            : null,
        }),
      [RUNS]: () => {
        started = true;
        return json({ job_id: "job-1", resource_id: "run-1", status: "queued" }, 202);
      },
    });
    await renderSignedIn("/");
    expect(
      await screen.findByText(/120 analysable records · 120 added since the last run/),
    ).toBeInTheDocument();
    expect(screen.getByText("No analysis has run yet in this workspace.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Run analysis" }));
    expect(await screen.findByText("Reading the meaning of each record")).toBeInTheDocument();
    expect(screen.getByText("64 of 120 records")).toBeInTheDocument();
    // Too early to estimate: no time is shown until the server gives one.
    expect(screen.queryByText(/left in this step/)).toBeNull();
    expect(screen.getByRole("button", { name: "Analysis running…" })).toBeDisabled();
    const post = fetchMock.mock.calls.find(
      ([u, init]) => requestPath(u) === RUNS && init?.method === "POST",
    );
    expect(new Headers(post?.[1]?.headers).get("Idempotency-Key")).toMatch(/^[0-9a-f-]{36}$/);
    expect(JSON.parse(post?.[1]?.body as string)).toEqual({ mode: "incremental" });
  });

  it("offers a full re-analysis once a run exists (IMP-86)", async () => {
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [STATUS]: () =>
        json({
          analysable_records: 120,
          records_since_last_run: 5,
          current_run: run,
          latest_run: run,
        }),
      [RUNS]: () => json({ job_id: "job-2", resource_id: "run-2", status: "queued" }, 202),
    });
    await renderSignedIn("/");
    await userEvent.click(await screen.findByRole("button", { name: "Full re-analysis" }));
    await waitFor(() => {
      const post = fetchMock.mock.calls.find(
        ([u, init]) => requestPath(u) === RUNS && init?.method === "POST",
      );
      expect(JSON.parse(post?.[1]?.body as string)).toEqual({ mode: "full" });
    });
  });

  it("shows the last run's results and keeps them when a new run fails", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [STATUS]: () =>
        json({
          analysable_records: 120,
          records_since_last_run: 5,
          current_run: run,
          latest_run: {
            ...run,
            id: "run-2",
            status: "failed",
            is_current: false,
            error: "The analysis stopped: ModelUnavailableError.",
          },
        }),
    });
    await renderSignedIn("/");
    expect(await screen.findByText("The last run failed")).toBeInTheDocument();
    expect(screen.getByText(/Previous results are still shown/)).toBeInTheDocument();
    expect(screen.getByText("118")).toBeInTheDocument();
    expect(screen.getByText("Could not be read")).toBeInTheDocument();
    expect(screen.getByText("Themes found")).toBeInTheDocument();
    expect(screen.getByText("Request groups")).toBeInTheDocument();
    expect(screen.getByText("Not labelled")).toBeInTheDocument();
    expect(screen.getByText("Labelled by the fast classifier")).toBeInTheDocument();
    expect(screen.getByText("70 of 116")).toBeInTheDocument();
    expect(screen.getByText("Feedback by type")).toBeInTheDocument();
    expect(screen.getByText(/Bug reports/)).toBeInTheDocument();
  });

  it("explains a refused start (model runtime down)", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [STATUS]: () =>
        json({
          analysable_records: 3,
          records_since_last_run: 3,
          current_run: null,
          latest_run: null,
        }),
      [RUNS]: () =>
        apiError(
          503,
          "model_unavailable",
          "The model qwen3-embedding:0.6b is not available in Ollama.",
        ),
    });
    await renderSignedIn("/");
    await userEvent.click(await screen.findByRole("button", { name: "Run analysis" }));
    expect(await screen.findByText("The run could not start")).toBeInTheDocument();
    expect(screen.getByText(/is not available in Ollama/)).toBeInTheDocument();
  });

  it("hides the run button from Viewers", async () => {
    mockFetch({
      "/api/v1/auth/me": () =>
        json({
          ...signedInMe,
          memberships: [
            { workspace_id: workspaceId, workspace_name: "Checkout app", role: "viewer" },
          ],
        }),
      "/api/v1/health": () => json(healthyResponse),
      [STATUS]: () =>
        json({
          analysable_records: 3,
          records_since_last_run: 3,
          current_run: null,
          latest_run: null,
        }),
    });
    await renderSignedIn("/");
    expect(await screen.findByText(/3 analysable records/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Run analysis" })).toBeNull();
  });

  it("shows live counts and the time left once the server estimates it", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [STATUS]: () =>
        json({
          analysable_records: 1585,
          records_since_last_run: 0,
          current_run: run,
          latest_run: {
            ...run,
            id: "run-2",
            status: "running",
            is_current: false,
            step: "classify",
            progress: { step: "classify", done: 640, total: 1585, base: 0 },
            remaining_seconds: 200,
            report: null,
            finished_at: null,
          },
        }),
    });
    await renderSignedIn("/");
    expect(await screen.findByText("Labelling issues, requests and sentiment")).toBeInTheDocument();
    expect(screen.getByText("Step 2 of 6")).toBeInTheDocument();
    const bar = screen.getByRole("progressbar");
    expect(bar).toHaveTextContent("640 of 1,585 records");
    expect(bar).toHaveAttribute("aria-valuenow", "640");
    expect(bar).toHaveAttribute("aria-valuemax", "1585");
    expect(screen.getByText(/about 4 min left in this step/)).toBeInTheDocument();
  });

  it("says the step is finishing once every item is done", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [STATUS]: () =>
        json({
          analysable_records: 1585,
          records_since_last_run: 0,
          current_run: run,
          latest_run: {
            ...run,
            id: "run-2",
            status: "running",
            is_current: false,
            step: "requests",
            progress: { step: "requests", done: 400, total: 400, base: 0 },
            remaining_seconds: null,
            report: null,
            finished_at: null,
          },
        }),
    });
    await renderSignedIn("/");
    expect(await screen.findByText(/400 of 400 feature requests/)).toBeInTheDocument();
    expect(screen.getByText(/finishing this step/)).toBeInTheDocument();
  });

  it("puts the estimate in plain words", () => {
    expect(formatRemaining(0)).toBe("less than a minute left in this step");
    expect(formatRemaining(59)).toBe("less than a minute left in this step");
    expect(formatRemaining(61)).toBe("about 2 min left in this step");
    expect(formatRemaining(3600)).toBe("about 1 h left in this step");
    expect(formatRemaining(5400)).toBe("about 1 h 30 min left in this step");
  });
});
