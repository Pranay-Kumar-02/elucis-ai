import { describe, expect, it } from "vitest";

import { serviceSummary, workerMessage } from "@/features/system/status";
import type { CheckOut, HealthOut } from "@/lib/api/types";

const ok: CheckOut = { status: "ok", latency_ms: 1, detail: null };

function health(worker: CheckOut): HealthOut {
  return {
    status: worker.status === "ok" ? "ok" : "degraded",
    service: "elucis-api",
    version: "0.1.0",
    checks: { database: ok, model_runtime: ok, worker },
  };
}

describe("worker health", () => {
  it("reports a stopped worker in the shell summary", () => {
    const stopped = health({
      status: "unavailable",
      latency_ms: 1,
      detail: "jobs are waiting and no worker has picked them up",
    });
    expect(serviceSummary(stopped, false)).toEqual({
      label: "Background processing stopped",
      tone: "warning",
    });
    expect(serviceSummary(health({ ...ok, detail: "idle, no jobs waiting" }), false).tone).toBe(
      "success",
    );
  });

  it("explains each worker state with what to do next", () => {
    expect(workerMessage({ ...ok, detail: "idle, no jobs waiting" })).toMatch(/^Ready/);
    expect(
      workerMessage({ status: "unavailable", latency_ms: 1, detail: "no worker is connected" }),
    ).toMatch(/worker isn't running/);
    expect(workerMessage({ ...ok, detail: "processing jobs" })).toBe("Processing jobs now.");
    expect(
      workerMessage({
        status: "unavailable",
        latency_ms: 1,
        detail: "a running job stopped sending heartbeats",
      }),
    ).toMatch(/Restart the worker/);
    expect(
      workerMessage({
        status: "unavailable",
        latency_ms: 1,
        detail: "jobs are waiting and no worker has picked them up",
      }),
    ).toMatch(/Start the worker/);
    expect(
      workerMessage({ status: "not_configured", latency_ms: null, detail: "needs the database" }),
    ).toMatch(/database is connected/);
  });
});
