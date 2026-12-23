import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import {
  healthyResponse,
  json,
  jsonBody,
  mockFetch,
  renderSignedIn,
  requestPath,
  signedInMe,
  workspaceId,
} from "@/test/utils";

const IMPORTS = `/api/v1/workspaces/${workspaceId}/imports`;

const finished = {
  id: "import-1",
  source_type: "review",
  status: "completed_with_errors",
  original_filename: "reviews.csv",
  source_file_id: "file-1",
  submitted_by: signedInMe.user.id,
  created_at: "2026-11-27T09:00:00Z",
  started_at: "2026-11-27T09:00:01Z",
  finished_at: "2026-11-27T09:00:04Z",
  job_id: "job-1",
  progress: { processed: 4, total: 4 },
  error: null,
  report: {
    received: 4,
    imported: 2,
    rejected: 1,
    duplicates: 1,
    filtered: { noise: 0, pii_failed: 0 },
    failed: 0,
    reconciled: true,
    flags: { occurred_at_unparseable: 1 },
    pii_masked: { EMAIL: 2 },
    date_range: { from: "2026-10-02T00:00:00Z", to: "2026-10-09T00:00:00Z" },
    not_checked: ["language"],
  },
};

const rowErrors = {
  items: [
    {
      id: "e1",
      row_number: 3,
      kind: "rejected",
      stage: "validation",
      field: "text",
      code: "text_missing",
      message: "Text is empty.",
    },
  ],
  next_cursor: null,
};

/** The i-th element, or a failed test when there is none. */
function at(list: HTMLElement[], i: number): HTMLElement {
  const el = list[i];
  if (!el) throw new Error(`no item ${String(i)}`);
  return el;
}

describe("import report (UI-04)", () => {
  it("shows the reconciliation, masked personal data and the rejected rows", async () => {
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${IMPORTS}/import-1`]: () => json(finished),
      [`${IMPORTS}/import-1/errors`]: () => json(rowErrors),
    });
    await renderSignedIn("/imports/import-1");
    expect(await screen.findByRole("heading", { name: "reviews.csv" })).toBeInTheDocument();
    expect(screen.getByText("Completed with errors")).toBeInTheDocument();
    expect(screen.getByText("Every row is accounted for")).toBeInTheDocument();
    expect(
      screen.getByText(
        "4 received = 2 imported + 1 rejected + 1 duplicates + 0 filtered + 0 failed",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("Email addresses: 2")).toBeInTheDocument();
    expect(screen.getByText("Date couldn't be read: 1")).toBeInTheDocument();
    expect(screen.getByText(/Not checked in this version: language./)).toBeInTheDocument();
    const table = await screen.findByRole("table");
    expect(within(table).getByText("Empty feedback text")).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText("Kind"), "failed");
    const filtered = fetchMock.mock.calls.filter(([u]) => requestPath(u).endsWith("/errors"));
    const last = filtered.at(-1)?.[0];
    expect(typeof last === "string" ? last : "").toContain("kind=failed");
  });

  it("shows progress while the import runs", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${IMPORTS}/import-1`]: () =>
        json({
          ...finished,
          status: "processing",
          report: null,
          progress: { processed: 500, total: 2000 },
        }),
    });
    await renderSignedIn("/imports/import-1");
    expect(await screen.findByText("500 of 2,000 rows")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "25");
  });

  it("shows the time spent in each stage while the import runs", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${IMPORTS}/import-1`]: () =>
        json({
          ...finished,
          status: "processing",
          report: null,
          progress: {
            processed: 500,
            total: 2000,
            seconds: {
              validate: 0.2,
              clean: 0.3,
              mask: 12.4,
              deduplicate: 0.1,
              filter: 0,
              store: 0.5,
            },
          },
          attempt: 2,
          max_attempts: 3,
          retry_at: null,
        }),
    });
    await renderSignedIn("/imports/import-1");
    const list = await screen.findByRole("list", { name: "Import stages" });
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(6);
    expect(at(items, 2)).toHaveTextContent("Mask personal details");
    expect(at(items, 2)).toHaveTextContent("12 s");
  });

  it("says when a stopped import will be retried", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${IMPORTS}/import-1`]: () =>
        json({
          ...finished,
          status: "processing",
          report: null,
          progress: { processed: 500, total: 2000 },
          attempt: 1,
          max_attempts: 3,
          retry_at: "2026-11-27T09:05:00Z",
        }),
    });
    await renderSignedIn("/imports/import-1");
    expect(await screen.findByText(/Attempt 1 of 3 stopped/)).toBeInTheDocument();
  });

  it("shows what each stage did once the import finished", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${IMPORTS}/import-1`]: () =>
        json({
          ...finished,
          report: {
            ...finished.report,
            filtered: { noise: 1, pii_failed: 0, spam: 2 },
            stages: {
              seconds: {
                validate: 0.1,
                clean: 0.2,
                mask: 3.2,
                deduplicate: 0.1,
                filter: 0,
                store: 0.4,
              },
              cleaned: 3,
              masked_records: 2,
            },
          },
        }),
      [`${IMPORTS}/import-1/errors`]: () => json(rowErrors),
    });
    await renderSignedIn("/imports/import-1");
    const list = await screen.findByRole("list", { name: "Import stages" });
    const items = within(list).getAllByRole("listitem");
    expect(at(items, 0)).toHaveTextContent("4 rows read · 1 rejected");
    expect(at(items, 1)).toHaveTextContent("3 cleaned · 1 filtered as noise");
    expect(at(items, 2)).toHaveTextContent("2 records masked (2 details)");
    expect(at(items, 2)).toHaveTextContent("3.2 s");
    expect(at(items, 3)).toHaveTextContent("1 duplicates");
    expect(at(items, 4)).toHaveTextContent("2 flagged");
    expect(at(items, 5)).toHaveTextContent("2 records stored");
  });

  it("explains a failed import", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${IMPORTS}/import-1`]: () =>
        json({
          ...finished,
          status: "failed",
          error: "Reconciliation error: the counts do not add up to the rows received.",
          report: { ...finished.report, reconciled: false },
        }),
      [`${IMPORTS}/import-1/errors`]: () => json({ items: [], next_cursor: null }),
    });
    await renderSignedIn("/imports/import-1");
    expect(await screen.findByText("The import failed")).toBeInTheDocument();
    expect(screen.getByText(/Reconciliation error/)).toBeInTheDocument();
    expect(screen.getByText("Counts do not add up")).toBeInTheDocument();
    expect(await screen.findByText("No rejected or failed rows")).toBeInTheDocument();
    // The duplicate is not an error, but it did not make it through.
    expect(
      screen.getByText(
        "1 row was set aside as duplicates or filtered; the report above counts them.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText("Every row made it through.")).toBeNull();
  });
});

describe("records flagged as spam or AI instructions", () => {
  it("uses the same name as the Review page", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${IMPORTS}/import-1`]: () =>
        json({ ...finished, report: { ...finished.report, filtered: { spam: 1 } } }),
      [`${IMPORTS}/import-1/errors`]: () => json({ items: [], next_cursor: null }),
    });
    await renderSignedIn("/imports/import-1");
    expect(await screen.findByText("Spam or AI instructions: 1")).toBeInTheDocument();
  });
});

describe("imports page roles and history", () => {
  it("shows Viewers the history only", async () => {
    mockFetch({
      "/api/v1/auth/me": () =>
        json({
          ...signedInMe,
          memberships: [
            { workspace_id: workspaceId, workspace_name: "Checkout app", role: "viewer" },
          ],
        }),
      "/api/v1/health": () => json(healthyResponse),
      "/api/v1/dev/sources/adapters": () => json([]),
      [IMPORTS]: () => json({ items: [finished], next_cursor: null }),
    });
    await renderSignedIn("/imports");
    expect(await screen.findByText("Viewing only")).toBeInTheDocument();
    expect(screen.queryByLabelText(/choose a file/i)).toBeNull();
    const link = await screen.findByRole("link", { name: "reviews.csv" });
    expect(link).toHaveAttribute("href", "/imports/import-1");
    expect(screen.getByText("Completed with errors")).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Duplicates" })).toBeInTheDocument();
  });

  it("warns when the same file was imported before (DR-10)", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      "/api/v1/dev/sources/adapters": () => json([]),
      [IMPORTS]: () => json({ items: [], next_cursor: null }),
      [`/api/v1/workspaces/${workspaceId}/files`]: () =>
        json(
          {
            input: "file",
            original_filename: "copy.csv",
            size_bytes: 20,
            sha256: "ab".repeat(32),
            detected_format: "csv",
            detected_encoding: "utf-8",
            csv_delimiter: ",",
            transcript_mode: null,
            record_count: 1,
            columns: ["review"],
            preview_rows: [["Slow"]],
            total_rows: 1,
            warnings: [],
            source_type: "review",
            required_fields: ["text"],
            suggested_mapping: { text: "review" },
            id: "file-2",
            duplicate_of_file: {
              id: "file-1",
              original_filename: "reviews.csv",
              uploaded_at: "2026-11-26T09:00:00Z",
            },
          },
          201,
        ),
    });
    await renderSignedIn("/imports");
    await userEvent.upload(
      screen.getByLabelText(/choose a file/i),
      new File(["review\nSlow\n"], "copy.csv"),
    );
    expect(await screen.findByText("This file was imported before")).toBeInTheDocument();
    expect(screen.getByText(/same content as reviews.csv/)).toBeInTheDocument();
  });
});

describe("an import in the analysis (IMP-83)", () => {
  const scopes = `/api/v1/workspaces/${workspaceId}/insights/imports`;
  const scope = (records: number) => [
    {
      id: "import-1",
      original_filename: "reviews.csv",
      source_type: "review",
      created_at: "2026-12-01T10:00:00Z",
      records,
    },
  ];

  it("links to Insights, Requests and Priorities limited to this import", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${IMPORTS}/import-1`]: () => json(finished),
      [`${IMPORTS}/import-1/errors`]: () => json(rowErrors),
      [scopes]: () => json(scope(2)),
    });
    await renderSignedIn("/imports/import-1");
    const panel = await screen.findByRole("region", { name: "In the analysis" });
    expect(
      within(panel).getByText(/2 records of this import are in the latest analysis/),
    ).toBeVisible();
    for (const [name, path] of [
      ["Insights for this import", "/insights"],
      ["Requests for this import", "/requests"],
      ["Priorities for this import", "/priorities"],
    ] as const) {
      expect(within(panel).getByRole("link", { name })).toHaveAttribute(
        "href",
        `${path}?import=import-1`,
      );
    }
  });

  it("says when the import is not analysed yet", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${IMPORTS}/import-1`]: () => json(finished),
      [`${IMPORTS}/import-1/errors`]: () => json(rowErrors),
      [scopes]: () => json(scope(0)),
    });
    await renderSignedIn("/imports/import-1");
    const panel = await screen.findByRole("region", { name: "In the analysis" });
    expect(within(panel).getByText(/not in the latest analysis yet/)).toBeVisible();
    expect(within(panel).queryByRole("link")).toBeNull();
  });
});

describe("removing an import (API-19, IMP-89)", () => {
  const impact = {
    import_id: "import-1",
    name: "reviews.csv",
    records: 2,
    analysed: 2,
    themes: 1,
    request_groups: 0,
    documents: 1,
    milestones: 0,
    answers: 0,
    human_labels: 0,
    files: 1,
    theme_names: 0,
    group_names: 0,
    metric_observations: 0,
  };

  it("shows the impact, then removes only after the exact name is typed", async () => {
    let removing = false;
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${IMPORTS}/import-1`]: (_path, init) => {
        if (init?.method === "DELETE") {
          removing = true;
          return json({ job_id: "job-9", resource_id: "import-1", status: "queued" }, 202);
        }
        return json({ ...finished, removing });
      },
      [`${IMPORTS}/import-1/errors`]: () => json(rowErrors),
      [`${IMPORTS}/import-1/deletion-impact`]: () => json(impact),
    });
    await renderSignedIn("/imports/import-1");
    const panel = await screen.findByRole("region", { name: "Remove this import" });
    expect(within(panel).getByText(/never the text/)).toBeInTheDocument();
    await userEvent.click(within(panel).getByRole("button", { name: "Remove import…" }));

    expect(await within(panel).findByText("2 feedback records deleted")).toBeInTheDocument();
    expect(within(panel).getByText(/Cited in 1 PRD or report/)).toBeInTheDocument();
    expect(within(panel).getByText(/because it holds the original text/)).toBeInTheDocument();
    expect(within(panel).getByText(/This is permanent and cannot be undone/)).toBeInTheDocument();
    const button = within(panel).getByRole("button", { name: "Remove import permanently" });
    const confirm = within(panel).getByLabelText(/to confirm/);
    expect(button).toBeDisabled();
    await userEvent.type(confirm, "reviews.cs");
    expect(button).toBeDisabled();
    await userEvent.type(confirm, "v");
    expect(button).toBeEnabled();
    await userEvent.click(button);

    expect(await screen.findByText("Removing this import…")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Remove this import" })).toBeNull();
    const call = fetchMock.mock.calls.find(([, init]) => init?.method === "DELETE");
    expect(requestPath(call?.[0] ?? "")).toBe(`${IMPORTS}/import-1`);
    expect(jsonBody(call?.[1])).toEqual({ confirm_name: "reviews.csv" });
    expect(new Headers(call?.[1]?.headers).get("Idempotency-Key")).toMatch(/^[0-9a-f-]{36}$/);
  });

  it.each(["editor", "viewer"])("offers no removal to an %s", async (role) => {
    const fetchMock = mockFetch({
      "/api/v1/auth/me": () =>
        json({
          ...signedInMe,
          memberships: [{ ...signedInMe.memberships[0], role }],
        }),
      "/api/v1/health": () => json(healthyResponse),
      [`${IMPORTS}/import-1`]: () => json(finished),
      [`${IMPORTS}/import-1/errors`]: () => json(rowErrors),
    });
    await renderSignedIn("/imports/import-1");
    expect(await screen.findByRole("heading", { name: "reviews.csv" })).toBeInTheDocument();
    expect(screen.queryByText("Remove this import")).toBeNull();
    expect(fetchMock.mock.calls.some(([u]) => requestPath(u).endsWith("/deletion-impact"))).toBe(
      false,
    );
  });

  it("marks an import being removed in the history", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [IMPORTS]: () => json({ items: [{ ...finished, removing: true }], next_cursor: null }),
    });
    await renderSignedIn("/imports");
    expect(await screen.findByText("Removing…")).toBeInTheDocument();
  });
});
