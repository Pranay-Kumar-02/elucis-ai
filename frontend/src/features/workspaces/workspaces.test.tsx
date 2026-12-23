import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import {
  apiError,
  healthyResponse,
  json,
  mockFetch,
  renderSignedIn,
  jsonBody,
  requestPath,
  signedInMe,
  workspaceId,
} from "@/test/utils";

const workspace = {
  id: workspaceId,
  name: "Checkout app",
  description: "Payments",
  product_name: null,
  product_description: null,
  target_users: null,
  glossary: {},
  role: "owner",
  created_at: "2026-11-26T09:00:00Z",
  gemini_fallback: false,
  gemini_available: false,
  mask_allowlist: [] as string[],
};

const members = {
  items: [
    {
      user_id: signedInMe.user.id,
      email: signedInMe.user.email,
      display_name: "Priya",
      role: "owner",
      added_at: "2026-11-26T09:00:00Z",
    },
    {
      user_id: "2d2e8f1a-1b2c-4d5e-8f90-a1b2c3d4e5f6",
      email: "arjun@example.test",
      display_name: null,
      role: "viewer",
      added_at: "2026-11-26T10:00:00Z",
    },
  ],
  next_cursor: null,
};

function asRole(role: "owner" | "editor" | "viewer") {
  return {
    ...signedInMe,
    memberships: [{ workspace_id: workspaceId, workspace_name: "Checkout app", role }],
  };
}

describe("workspaces", () => {
  it("guides a new user to create a first workspace, sending the CSRF token", async () => {
    let memberships: unknown[] = [];
    const fetchMock = mockFetch({
      "/api/v1/auth/me": () => json({ ...signedInMe, memberships }),
      "/api/v1/health": () => json(healthyResponse),
      "/api/v1/workspaces": (_path, init) => {
        if (init?.method === "POST") {
          memberships = signedInMe.memberships;
          return json(workspace, 201);
        }
        return json({ items: [], next_cursor: null });
      },
    });
    await renderSignedIn("/workspaces");
    expect(await screen.findByText("Create your first workspace")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Name"), "Checkout app");
    await userEvent.click(screen.getByRole("button", { name: "Create workspace" }));

    expect(
      await screen.findByRole("heading", { name: "Welcome to Elucis AI" }),
    ).toBeInTheDocument();
    const post = fetchMock.mock.calls.find(
      ([input, init]) => requestPath(input) === "/api/v1/workspaces" && init?.method === "POST",
    );
    expect(jsonBody(post?.[1])).toEqual({ name: "Checkout app" });
    expect(new Headers(post?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
  });

  it("lets Owners manage members, defaulting new members to Viewer", async () => {
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`/api/v1/workspaces/${workspaceId}/members`]: (_path, init) =>
        init?.method === "POST" ? json(members.items[1], 201) : json(members),
    });
    await renderSignedIn("/settings/members");
    expect(await screen.findByText("arjun@example.test")).toBeInTheDocument();
    expect(screen.getByLabelText("Role")).toHaveValue("viewer"); // SEC-21
    expect(screen.getByLabelText("Role of arjun@example.test")).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Email"), "new@example.test");
    await userEvent.click(screen.getByRole("button", { name: "Add member" }));
    await waitFor(() => {
      const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
      expect(jsonBody(post?.[1])).toEqual({
        email: "new@example.test",
        role: "viewer",
      });
    });
  });

  it("confirms a role change once it is saved", async () => {
    const arjun = "2d2e8f1a-1b2c-4d5e-8f90-a1b2c3d4e5f6";
    let role = "viewer";
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`/api/v1/workspaces/${workspaceId}/members`]: () =>
        json({ ...members, items: [members.items[0], { ...members.items[1], role }] }),
      [`/api/v1/workspaces/${workspaceId}/members/${arjun}`]: (_path, init) => {
        role = (jsonBody(init) as { role: string }).role;
        return json({ ...members.items[1], role });
      },
    });
    await renderSignedIn("/settings/members");
    const select = await screen.findByLabelText("Role of arjun@example.test");
    await userEvent.selectOptions(select, "editor");
    expect(await screen.findByText("Saved: Editor")).toBeInTheDocument();
  });

  it("shows other roles the member list without any controls", async () => {
    mockFetch({
      "/api/v1/auth/me": () => json(asRole("viewer")),
      "/api/v1/health": () => json(healthyResponse),
      [`/api/v1/workspaces/${workspaceId}/members`]: () => json(members),
    });
    await renderSignedIn("/settings/members");
    expect(await screen.findByText("arjun@example.test")).toBeInTheDocument();
    expect(screen.getByText(/Only Owners can add members/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add member" })).toBeNull();
    const table = screen.getByRole("table");
    expect(within(table).queryByRole("combobox")).toBeNull(); // no role selectors
    expect(within(table).getByText("Viewer")).toBeInTheDocument(); // roles shown as text
    expect(within(table).queryByRole("button")).toBeNull(); // no remove buttons
  });

  it("makes settings read-only for non-Owners and hides deletion", async () => {
    mockFetch({
      "/api/v1/auth/me": () => json(asRole("editor")),
      "/api/v1/health": () => json(healthyResponse),
      [`/api/v1/workspaces/${workspaceId}`]: () => json({ ...workspace, role: "editor" }),
    });
    await renderSignedIn("/settings/general");
    expect(await screen.findByText(/Only Owners can change these settings/)).toBeInTheDocument();
    expect(screen.getByLabelText("Workspace name")).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Save changes" })).toBeNull();
    expect(screen.queryByText("Delete workspace")).toBeNull();
  });

  it("deletes only after the exact name is typed, then follows the job to completion", async () => {
    let deleted = false;
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      "/api/v1/workspaces": () => json({ items: deleted ? [] : [workspace], next_cursor: null }),
      [`/api/v1/workspaces/${workspaceId}`]: (_path, init) => {
        if (init?.method === "DELETE") {
          deleted = true;
          return json({ job_id: "job-1", resource_id: workspaceId, status: "queued" }, 202);
        }
        return deleted
          ? apiError(404, "not_found", "The resource was not found.")
          : json(workspace);
      },
    });
    await renderSignedIn("/settings/general");
    const confirm = await screen.findByLabelText(/to confirm/);
    const button = screen.getByRole("button", { name: "Delete workspace" });
    expect(button).toBeDisabled();
    await userEvent.type(confirm, "Checkout ap");
    expect(button).toBeDisabled();
    await userEvent.type(confirm, "p");
    expect(button).toBeEnabled();
    await userEvent.click(button);

    expect(await screen.findByText("Workspace deleted", {}, { timeout: 4000 })).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([, init]) => init?.method === "DELETE");
    expect(jsonBody(call?.[1])).toEqual({ confirm_name: "Checkout app" });
    const headers = new Headers(call?.[1]?.headers);
    expect(headers.get("Idempotency-Key")).toMatch(/^[0-9a-f-]{36}$/);
    expect(headers.get("X-CSRF-Token")).toBe("csrf-test-token");
  });

  it("keeps the Gemini backup off and explains why when the server has no key", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`/api/v1/workspaces/${workspaceId}`]: () => json(workspace),
    });
    await renderSignedIn("/settings/general");
    const toggle = await screen.findByRole("switch", {
      name: /Use Google Gemini as a backup/,
    });
    expect(toggle).not.toBeChecked();
    expect(toggle).toBeDisabled();
    expect(screen.getByText(/GEMINI_API_KEY is not set on the server/)).toBeInTheDocument();
    expect(screen.getByText(/human reviewers may read it/)).toBeInTheDocument();
  });

  it("lets an Owner turn the Gemini backup on when a key is configured", async () => {
    let current = { ...workspace, gemini_available: true };
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`/api/v1/workspaces/${workspaceId}`]: (_path, init) => {
        if (init?.method === "PATCH") current = { ...current, gemini_fallback: true };
        return json(current);
      },
    });
    await renderSignedIn("/settings/general");
    const toggle = await screen.findByRole("switch", { name: /Use Google Gemini as a backup/ });
    expect(toggle).toBeEnabled();
    await userEvent.click(toggle);
    await waitFor(() => {
      expect(screen.getByRole("switch", { name: /Use Google Gemini as a backup/ })).toBeChecked();
    });
    const patch = fetchMock.mock.calls.find(([, init]) => init?.method === "PATCH");
    expect(jsonBody(patch?.[1])).toEqual({ gemini_fallback: true });
  });

  it("shows other roles the backup setting read-only", async () => {
    mockFetch({
      "/api/v1/auth/me": () => json(asRole("editor")),
      "/api/v1/health": () => json(healthyResponse),
      [`/api/v1/workspaces/${workspaceId}`]: () =>
        json({ ...workspace, role: "editor", gemini_available: true, gemini_fallback: true }),
    });
    await renderSignedIn("/settings/general");
    const toggle = await screen.findByRole("switch", { name: /Use Google Gemini as a backup/ });
    expect(toggle).toBeChecked();
    expect(toggle).toBeDisabled();
    expect(screen.getByText(/Only Owners can change this/)).toBeInTheDocument();
  });

  it("lets an Owner keep the product's name and other words out of masking", async () => {
    let current = { ...workspace, product_name: "Brindlewick", mask_allowlist: ["Acme Cloud"] };
    const patches: unknown[] = [];
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`/api/v1/workspaces/${workspaceId}`]: (_path, init) => {
        if (init?.method === "PATCH") {
          const body = jsonBody(init) as { mask_allowlist: string[] };
          patches.push(body);
          current = { ...current, mask_allowlist: body.mask_allowlist };
        }
        return json(current);
      },
    });
    await renderSignedIn("/settings/general");
    const list = await screen.findByRole("list", { name: "Names never masked" });
    expect(within(list).getByText("Acme Cloud")).toBeVisible();

    await userEvent.click(screen.getByRole("button", { name: "Add “Brindlewick”" }));
    await waitFor(() => {
      expect(within(list).getByText("Brindlewick")).toBeVisible();
    });
    expect(screen.queryByRole("button", { name: "Add “Brindlewick”" })).toBeNull();

    const input = screen.getByLabelText("Add a name");
    await userEvent.type(input, "acme cloud");
    expect(screen.getByText("Already in the list.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Add" })).toBeDisabled();
    await userEvent.clear(input);
    await userEvent.type(input, "  Brindle Docs ");
    await userEvent.click(screen.getByRole("button", { name: "Add" }));
    await waitFor(() => {
      expect(input).toHaveValue("");
    });
    await userEvent.click(screen.getByRole("button", { name: "Remove Acme Cloud" }));
    await waitFor(() => {
      expect(patches).toHaveLength(3);
    });
    expect(patches).toEqual([
      { mask_allowlist: ["Acme Cloud", "Brindlewick"] },
      { mask_allowlist: ["Acme Cloud", "Brindlewick", "Brindle Docs"] },
      { mask_allowlist: ["Brindlewick", "Brindle Docs"] },
    ]);
  });

  it("shows other roles the never-masked names read-only", async () => {
    mockFetch({
      "/api/v1/auth/me": () => json(asRole("viewer")),
      "/api/v1/health": () => json(healthyResponse),
      [`/api/v1/workspaces/${workspaceId}`]: () =>
        json({ ...workspace, role: "viewer", mask_allowlist: ["Brindlewick"] }),
    });
    await renderSignedIn("/settings/general");
    const list = await screen.findByRole("list", { name: "Names never masked" });
    expect(within(list).getByText("Brindlewick")).toBeVisible();
    expect(screen.queryByRole("button", { name: /Remove/ })).toBeNull();
    expect(screen.queryByLabelText("Add a name")).toBeNull();
    expect(screen.getByText("Only Owners can edit this list.")).toBeVisible();
  });
});

describe("members and access (IMP-84)", () => {
  const WS = `/api/v1/workspaces/${workspaceId}`;
  const arjun = "2d2e8f1a-1b2c-4d5e-8f90-a1b2c3d4e5f6";
  const permissions = {
    roles: ["owner", "editor", "viewer"],
    your_role: "viewer",
    rows: [
      { area: "insights", label: "See Insights, themes and feature requests", min_role: "viewer" },
      { area: "analysis", label: "Run the analysis", min_role: "editor" },
      { area: "workspaces", label: "Manage members and invitations", min_role: "owner" },
    ],
  };
  const withActive = (active: boolean) => ({
    ...members,
    items: [
      { ...members.items[0], active: true, deactivated_at: null },
      {
        ...members.items[1],
        active,
        deactivated_at: active ? null : "2026-12-20T10:00:00Z",
      },
    ],
  });

  it("deactivates and reactivates a member, never the signed-in Owner", async () => {
    let active = true;
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/members`]: () => json(withActive(active)),
      [`${WS}/invitations`]: () => json([]),
      [`${WS}/members/${arjun}/deactivate`]: () => {
        active = false;
        return json(withActive(false).items[1]);
      },
      [`${WS}/members/${arjun}/reactivate`]: () => {
        active = true;
        return json(withActive(true).items[1]);
      },
    });
    await renderSignedIn("/settings/members");
    await userEvent.click(
      await screen.findByRole("button", { name: "Deactivate arjun@example.test" }),
    );
    expect(await screen.findByText("Deactivated")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Deactivate Priya/ })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Reactivate arjun@example.test" }));
    await waitFor(() => {
      expect(screen.queryByText("Deactivated")).toBeNull();
    });
    const posts = fetchMock.mock.calls.filter(([, init]) => init?.method === "POST");
    expect(posts.map(([u]) => requestPath(u))).toEqual([
      `${WS}/members/${arjun}/deactivate`,
      `${WS}/members/${arjun}/reactivate`,
    ]);
  });

  it("offers an invitation link when no account has the email, shown once", async () => {
    let open: unknown[] = [];
    const invitation = {
      id: "inv-1",
      email: "new@example.test",
      role: "editor",
      created_at: "2026-12-22T09:00:00Z",
      expires_at: "2027-01-05T09:00:00Z",
      expired: false,
    };
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/members`]: (_path, init) =>
        init?.method === "POST"
          ? apiError(404, "not_found", "No registered user has this email.")
          : json(withActive(true)),
      [`${WS}/invitations`]: (_path, init) => {
        if (init?.method === "POST") {
          open = [invitation];
          return json({ invitation, token: "tok_abcdefghijklmnopqrstuvwxyz" }, 201);
        }
        return json(open);
      },
      [`${WS}/invitations/inv-1`]: () => {
        open = [];
        return new Response(null, { status: 204 });
      },
    });
    await renderSignedIn("/settings/members");
    await userEvent.type(await screen.findByLabelText("Email"), "new@example.test");
    await userEvent.selectOptions(screen.getByLabelText("Role"), "editor");
    await userEvent.click(screen.getByRole("button", { name: "Add member" }));
    await userEvent.click(await screen.findByRole("button", { name: "Create invitation link" }));
    const link = await screen.findByLabelText("Invitation link");
    // The token rides in the fragment, never in a path a server logs.
    expect(link).toHaveTextContent(/\/invite#tok_abcdefghijklmnopqrstuvwxyz$/);
    const post = fetchMock.mock.calls.find(
      ([u, init]) => requestPath(u) === `${WS}/invitations` && init?.method === "POST",
    );
    expect(jsonBody(post?.[1])).toEqual({ email: "new@example.test", role: "editor" });

    const list = await screen.findByRole("list", { name: "Open invitations" });
    await userEvent.click(
      within(list).getByRole("button", { name: "Revoke the invitation for new@example.test" }),
    );
    await waitFor(() => {
      expect(screen.queryByRole("list", { name: "Open invitations" })).toBeNull();
    });
  });

  it("shows every member the permission matrix with their role marked", async () => {
    mockFetch({
      "/api/v1/auth/me": () => json(asRole("viewer")),
      "/api/v1/health": () => json(healthyResponse),
      [`${WS}/members`]: () => json(withActive(true)),
      [`${WS}/permissions`]: () => json(permissions),
    });
    await renderSignedIn("/settings/members");
    const matrix = await screen.findByRole("table", { name: "Permissions by role" });
    const row = within(matrix).getByRole("row", { name: /Run the analysis/ });
    // The area names its row (a row header), so screen readers read it with each cell.
    expect(within(row).getByRole("rowheader")).toHaveTextContent("Run the analysis");
    const cells = within(row).getAllByRole("cell");
    expect(cells.map((c) => c.textContent)).toEqual(["Allowed", "Allowed", "Not allowed"]);
    expect(
      within(matrix).getByRole("columnheader", { name: /Viewer\s*\(you\)/ }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Deactivate/ })).toBeNull();
  });
});

describe("invitation page (IMP-84)", () => {
  const preview = {
    workspace_name: "Checkout app",
    role: "editor",
    email: signedInMe.user.email,
    invited_by: "Priya",
    expires_at: "2027-01-05T09:00:00Z",
    email_matches: true,
  };

  it("joins the workspace with the token from the fragment", async () => {
    const fetchMock = mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      "/api/v1/invitations/preview": () => json(preview),
      "/api/v1/invitations/accept": () =>
        json({ workspace_id: workspaceId, workspace_name: "Checkout app", role: "editor" }),
    });
    await renderSignedIn("/invite#tok_abcdefghijklmnopqrstuvwxyz");
    expect(await screen.findByText("Join Checkout app")).toBeInTheDocument();
    expect(screen.getByText(/Priya invited you as Editor/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Join as Editor" }));
    await waitFor(() => {
      const accept = fetchMock.mock.calls.find(
        ([u]) => requestPath(u) === "/api/v1/invitations/accept",
      );
      expect(jsonBody(accept?.[1])).toEqual({ token: "tok_abcdefghijklmnopqrstuvwxyz" });
    });
  });

  it("explains an invitation for another email, and a spent link", async () => {
    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      "/api/v1/invitations/preview": () =>
        json({ ...preview, email: "someone@example.test", email_matches: false }),
    });
    const first = await renderSignedIn("/invite#tok_abcdefghijklmnopqrstuvwxyz");
    expect(
      await screen.findByText(/This invitation is for someone@example.test/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Join/ })).toBeNull();
    first.unmount();

    mockFetch({
      "/api/v1/health": () => json(healthyResponse),
      "/api/v1/invitations/preview": () =>
        apiError(404, "not_found", "This invitation link is not valid."),
    });
    await renderSignedIn("/invite#tok_abcdefghijklmnopqrstuvwxyz");
    expect(await screen.findByText("This invitation cannot be used")).toBeInTheDocument();
  });
});
