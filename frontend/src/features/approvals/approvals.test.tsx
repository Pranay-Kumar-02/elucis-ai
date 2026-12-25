import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { doc, DOC } from "@/features/documents/documents.fixture";
import { roadmap, RM } from "@/features/roadmap/roadmap.fixture";
import type { DecisionOut } from "@/lib/api/types";
import {
  apiError,
  healthyResponse,
  json,
  jsonBody,
  mockFetch,
  renderSignedIn,
  signedInMe,
  workspaceId,
} from "@/test/utils";

const WS = `/api/v1/workspaces/${workspaceId}`;
const approval: DecisionOut = {
  id: "a1",
  decision: "approved",
  version: 1,
  content_hash: "ab",
  by: "Ravi",
  at: "2026-12-05T09:00:00Z",
  reason: null,
  acknowledged: 0,
};
const sentBack: DecisionOut = { ...approval, decision: "sent_back", reason: "Goals need a target" };
const clean = { ...doc, issues: 0, issues_list: [] };
const viewer = {
  ...signedInMe,
  memberships: [{ ...signedInMe.memberships[0], role: "viewer" }],
};
const panel = () => screen.findByRole("region", { name: "Approval" });

describe("PRD approval (FR-DOC-08)", () => {
  it("approves the version on screen and shows who and when", async () => {
    let sent: unknown;
    let current = clean;
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/documents/${DOC}`]: () => json(current),
      [`${WS}/documents/${DOC}/approve`]: (_path, init) => {
        sent = jsonBody(init);
        current = {
          ...clean,
          status: "approved",
          last_decision: approval,
          decisions: [approval],
        };
        return json(current);
      },
    });
    await renderSignedIn(`/prds/${DOC}`);
    await userEvent.click(within(await panel()).getByRole("button", { name: "Approve" }));
    expect(await within(await panel()).findByText(/Approved by Ravi/)).toBeVisible();
    expect(sent).toEqual({ version: 1, acknowledged_claim_ids: [] });
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });

  it("asks to tick every flagged claim before approving", async () => {
    let sent: unknown;
    const flagged = {
      ...doc,
      issues_list: [
        ...doc.issues_list,
        {
          id: "f2",
          section: "evidence",
          kind: "uncited_statement" as const,
          detail: "No evidence cited",
        },
      ],
    };
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/documents/${DOC}`]: () => json(flagged),
      [`${WS}/documents/${DOC}/approve`]: (_path, init) => {
        sent = jsonBody(init);
        return json({ ...flagged, status: "approved", last_decision: approval });
      },
    });
    await renderSignedIn(`/prds/${DOC}`);
    const region = await panel();
    await userEvent.click(within(region).getByRole("button", { name: "Approve…" }));
    const approve = within(region).getByRole("button", { name: "Approve" });
    const box = (name: RegExp) => within(region).getByRole("checkbox", { name });
    expect(approve).toBeDisabled();
    await userEvent.click(box(/E9/));
    expect(approve).toBeDisabled();
    await userEvent.click(box(/No evidence cited/));
    await userEvent.click(approve);
    await waitFor(() => {
      expect(sent).toEqual({ version: 1, acknowledged_claim_ids: ["f1", "f2"] });
    });
  });

  it("sends a PRD back only with a reason, then shows it", async () => {
    let sent: unknown;
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/documents/${DOC}`]: () => json(clean),
      [`${WS}/documents/${DOC}/send-back`]: (_path, init) => {
        sent = jsonBody(init);
        return json({ ...clean, last_decision: sentBack, decisions: [sentBack] });
      },
    });
    await renderSignedIn(`/prds/${DOC}`);
    const region = await panel();
    await userEvent.click(within(region).getByRole("button", { name: "Send back…" }));
    const submit = within(region).getByRole("button", { name: "Send back" });
    expect(submit).toBeDisabled();
    await userEvent.type(within(region).getByLabelText("What has to change?"), "Goals");
    await userEvent.click(submit);
    expect(await within(region).findByText(/Sent back by Ravi/)).toBeVisible();
    expect(within(region).getByText("Goals need a target")).toBeVisible();
    expect(sent).toEqual({ version: 1, reason: "Goals" });
    // One decision per version: the next one needs an edit.
    expect(within(region).queryByRole("button", { name: "Approve" })).toBeNull();
  });

  it("keeps older approvals in the history of a new draft", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/documents/${DOC}`]: () =>
        json({ ...clean, current_version: 2, decisions: [approval] }),
    });
    await renderSignedIn(`/prds/${DOC}`);
    const region = await panel();
    expect(within(region).getByText("Draft, not approved yet.")).toBeVisible();
    await userEvent.click(within(region).getByText("Earlier decisions (1)"));
    expect(within(region).getByText(/Version 1 approved by Ravi/)).toBeVisible();
  });

  it("says so when someone else decided first", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/documents/${DOC}`]: () => json(clean),
      [`${WS}/documents/${DOC}/approve`]: () =>
        apiError(409, "already_decided", "This version was already approved or sent back."),
    });
    await renderSignedIn(`/prds/${DOC}`);
    await userEvent.click(within(await panel()).getByRole("button", { name: "Approve" }));
    expect(await screen.findByText("Your decision was not saved")).toBeVisible();
  });

  it("shows Viewers the status without any action", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      "/api/v1/auth/me": () => json(viewer),
      [`${WS}/documents/${DOC}`]: () => json(clean),
    });
    await renderSignedIn(`/prds/${DOC}`);
    const region = await panel();
    expect(within(region).getByText("Draft, not approved yet.")).toBeVisible();
    expect(within(region).queryByRole("button")).toBeNull();
  });
});

describe("Roadmap approval", () => {
  const listed = {
    "/api/v1/health": () => json(healthyResponse),
    [`${WS}/roadmaps`]: () =>
      json({ items: [{ id: RM, name: "Roadmap", created_at: "x", item_count: 4 }] }),
  };

  it("approves the roadmap as it is on screen", async () => {
    let sent: unknown;
    mockFetch({
      ...listed,
      [`${WS}/roadmaps/${RM}`]: () => json(roadmap),
      [`${WS}/roadmaps/${RM}/approve`]: (_path, init) => {
        sent = jsonBody(init);
        const decision = { ...approval, version: null };
        return json({
          ...roadmap,
          status: "approved",
          last_decision: decision,
          decisions: [decision],
        });
      },
    });
    await renderSignedIn("/roadmap");
    const region = await panel();
    await userEvent.click(within(region).getByRole("button", { name: "Approve" }));
    expect(await within(region).findByText(/Approved by Ravi/)).toBeVisible();
    expect(sent).toEqual({ version: "v1" });
  });

  it("can still approve a roadmap that was sent back", async () => {
    mockFetch({
      ...listed,
      [`${WS}/roadmaps/${RM}`]: () =>
        json({ ...roadmap, last_decision: sentBack, decisions: [sentBack] }),
    });
    await renderSignedIn("/roadmap");
    const region = await panel();
    expect(within(region).getByText("Goals need a target")).toBeVisible();
    expect(within(region).getByRole("button", { name: "Approve" })).toBeEnabled();
  });
});
