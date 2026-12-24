import { render, screen, within } from "@testing-library/react";
import { beforeAll, describe, expect, it } from "vitest";

import { formatSeconds } from "@/components/pipeline/format";
import { PipelineStrip } from "@/features/dashboard/PipelineStrip";
import type { RunOut, StageOut } from "@/lib/api/types";
import { healthyResponse, json, mockFetch, renderSignedIn, workspaceId } from "@/test/utils";

beforeAll(async () => {
  await import("@/features/dashboard/DashboardPage");
}, 30_000);

const STATUS = `/api/v1/workspaces/${workspaceId}/analysis`;
const ORDER = ["screen", "embed", "classify", "cluster", "stats", "name", "requests", "activate"];

const stage = (name: string, extra: Partial<StageOut> = {}): StageOut => ({
  name,
  status: "waiting",
  started_at: null,
  finished_at: null,
  attempt: null,
  counts: {},
  error: null,
  ...extra,
});

const done = (name: string, seconds: number, counts: Record<string, number>) =>
  stage(name, {
    status: "done",
    started_at: "2026-12-21T09:00:00Z",
    finished_at: new Date(Date.parse("2026-12-21T09:00:00Z") + seconds * 1000).toISOString(),
    attempt: 1,
    counts,
  });

const base = {
  id: "run-1",
  is_current: true,
  created_at: "2026-12-21T09:00:00Z",
  started_at: "2026-12-21T09:00:00Z",
  job_id: "job-1",
  config: {},
  attempt: 1,
  max_attempts: 3,
  retry_at: null,
};

const report = {
  eligible: 1585,
  embedded: 1585,
  embedding_failed: 0,
  classified: 1580,
  by_classifier: 0,
  unclassified: 5,
  themes: 12,
  assigned: 900,
  requests: 30,
  request_records: 200,
  categories: {},
  steps: [],
};

function status(latest: object, current: object | null = null) {
  return mockFetch({
    "/api/v1/health": () => json(healthyResponse),
    [STATUS]: () =>
      json({
        analysable_records: 1585,
        records_since_last_run: 0,
        current_run: current,
        latest_run: latest,
      }),
  });
}

/** The i-th element, or a failed test when there is none. */
function at(list: HTMLElement[], i: number): HTMLElement {
  const el = list[i];
  if (!el) throw new Error(`no item ${String(i)}`);
  return el;
}

describe("pipeline stages of an analysis run (IMP-80)", () => {
  it("shows done stages with their counts and times, and the running stage's progress", async () => {
    status({
      ...base,
      status: "running",
      is_current: false,
      finished_at: null,
      step: "classify",
      progress: { step: "classify", done: 640, total: 1585, base: 0 },
      remaining_seconds: null,
      report: null,
      error: null,
      stages: [
        done("screen", 0.4, { checked: 1585, excluded: 3, newly_flagged: 1, cleared: 0 }),
        done("embed", 95, { embedded: 1585, failed: 0 }),
        stage("classify", { status: "running", started_at: new Date().toISOString(), attempt: 1 }),
        ...ORDER.slice(3).map((n) => stage(n)),
      ],
    });
    await renderSignedIn("/");
    const list = await screen.findByRole("list", { name: "Analysis stages" }, { timeout: 5000 });
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(8);
    expect(at(items, 0)).toHaveTextContent("1,585 records checked · 3 excluded · 1 newly flagged");
    expect(at(items, 0)).toHaveTextContent("0.4 s");
    expect(at(items, 1)).toHaveTextContent("1,585 embedded");
    expect(at(items, 1)).toHaveTextContent("1 min 35 s");
    expect(at(items, 2)).toHaveTextContent("Running");
    const bar = within(at(items, 2)).getByRole("progressbar");
    expect(bar).toHaveTextContent("640 of 1,585 records");
    expect(at(items, 3)).toHaveTextContent("Waiting");
  });

  it("follows a running analysis on the dashboard strip, and says when a step stopped", () => {
    const run = (stages: StageOut[], extra: Partial<RunOut> = {}): RunOut => ({
      ...base,
      status: "running",
      is_current: false,
      finished_at: null,
      step: "classify",
      progress: { step: "classify", done: 640, total: 1585, base: 0 },
      remaining_seconds: null,
      report: null,
      error: null,
      stages,
      ...extra,
    });
    const stages = [
      done("screen", 0.4, { checked: 1585, excluded: 3 }),
      done("embed", 95, { embedded: 1585 }),
      stage("classify", { status: "running" }),
      ...ORDER.slice(3).map((n) => stage(n)),
    ];
    const strip = (latest: RunOut) => (
      <PipelineStrip imports={[]} data={undefined} current={null} latest={latest} />
    );
    const view = render(strip(run(stages)));
    const steps = screen.getAllByRole("listitem");
    expect(steps).toHaveLength(8);
    expect(screen.getByText("An analysis is running")).toBeInTheDocument();
    expect(at(steps, 4)).toHaveTextContent("Step 5: DoneEmbed");
    expect(at(steps, 5)).toHaveTextContent("Step 6: RunningClassify640 of 1,585");
    expect(at(steps, 6)).toHaveTextContent("Step 7: WaitingGroup");

    view.rerender(
      strip(run(stages.map((s) => (s.name === "classify" ? { ...s, status: "retrying" } : s)))),
    );
    expect(at(screen.getAllByRole("listitem"), 5)).toHaveTextContent("Stopped, will retry");
  });

  it("says a stopped attempt will be retried, with the reason on its stage", async () => {
    status({
      ...base,
      status: "running",
      is_current: false,
      finished_at: null,
      step: "embed",
      progress: null,
      report: null,
      error: null,
      retry_at: "2026-12-21T09:05:00Z",
      stages: [
        done("screen", 1, { checked: 10, excluded: 0 }),
        stage("embed", {
          status: "retrying",
          started_at: "2026-12-21T09:00:01Z",
          attempt: 1,
          error: "The analysis stopped because the local AI runtime (Ollama) was not reachable.",
        }),
        ...ORDER.slice(2).map((n) => stage(n)),
      ],
    });
    await renderSignedIn("/");
    expect(await screen.findByText("Attempt 1 of 3 stopped")).toBeInTheDocument();
    const list = screen.getByRole("list", { name: "Analysis stages" });
    const embed = at(within(list).getAllByRole("listitem"), 1);
    expect(embed).toHaveTextContent("Stopped, will retry");
    expect(embed).toHaveTextContent("Ollama) was not reachable");
  });

  it("lists the stages of the failed run and of the finished one in its details", async () => {
    const finished = {
      ...base,
      status: "succeeded",
      finished_at: "2026-12-21T09:06:40Z",
      step: null,
      progress: null,
      report,
      error: null,
      stages: ORDER.map((n) => done(n, 10, n === "embed" ? { embedded: 1585, failed: 2 } : {})),
      tokens: {
        calls: 52,
        prompt_tokens: 120345,
        output_tokens: 20100,
        uncounted: 2,
        parts: {
          classify: { calls: 40, prompt_tokens: 100000, output_tokens: 20000, uncounted: 2 },
          embed: { calls: 12, prompt_tokens: 20345, output_tokens: 100, uncounted: 0 },
        },
      },
    };
    status(
      {
        ...base,
        id: "run-2",
        is_current: false,
        status: "failed",
        finished_at: "2026-12-21T10:00:00Z",
        step: null,
        progress: null,
        report: { error: "The analysis stopped." },
        error: "The analysis stopped.",
        stages: [
          done("screen", 1, { checked: 10, excluded: 0 }),
          stage("embed", {
            status: "failed",
            started_at: "2026-12-21T09:00:01Z",
            attempt: 3,
            error: "Ollama down",
          }),
          ...ORDER.slice(2).map((n) => stage(n)),
        ],
      },
      finished,
    );
    await renderSignedIn("/");
    const failed = await screen.findByRole(
      "list",
      { name: "Stages of the failed run" },
      { timeout: 5000 },
    );
    expect(at(within(failed).getAllByRole("listitem"), 1)).toHaveTextContent("Failed");
    const details = screen.getByRole("list", { name: "Stages of this run" });
    expect(at(within(details).getAllByRole("listitem"), 1)).toHaveTextContent(
      "1,585 embedded · 2 records could not be read",
    );
    expect(screen.getByText(/6 min 40 s in total/)).toBeInTheDocument();
    // IMP-82: the model server's token counts, in total and per stage in pipeline order.
    expect(
      screen.getByText(
        "Model tokens · 120,345 in, 20,100 out over 52 calls (2 without counts, not in the totals)",
      ),
    ).toBeInTheDocument();
    const tokens = screen.getByRole("list", { name: "Model tokens" });
    expect(
      within(tokens)
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual([
      "Embed: 20,345 in, 100 out over 12 calls",
      "Classify: 100,000 in, 20,000 out over 40 calls (2 without counts, not in the totals)",
    ]);
  });

  it("shows no stage list for runs made before stages were recorded", async () => {
    status(
      {
        ...base,
        status: "succeeded",
        finished_at: "2026-12-21T09:02:00Z",
        step: null,
        progress: null,
        report,
        error: null,
        stages: ORDER.map((n) => stage(n)),
      },
      {
        ...base,
        status: "succeeded",
        finished_at: "2026-12-21T09:02:00Z",
        step: null,
        progress: null,
        report,
        error: null,
        stages: ORDER.map((n) => stage(n)),
      },
    );
    await renderSignedIn("/");
    expect(await screen.findByText("Run details", {}, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Stages of this run" })).toBeNull();
  });

  it("formats durations", () => {
    expect(formatSeconds(0.01)).toBe("under 0.1 s");
    expect(formatSeconds(0.42)).toBe("0.4 s");
    expect(formatSeconds(42)).toBe("42 s");
    expect(formatSeconds(185)).toBe("3 min 05 s");
    expect(formatSeconds(3720)).toBe("1 h 02 min");
  });
});
