import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { recentFirst } from "@/features/assistant/format";
import type { ChatAnswer, ChatMessageOut, ChatSessionOut, ThemeOut } from "@/lib/api/types";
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
type Handlers = Parameters<typeof mockFetch>[0];

function theme(id: string, name: string, over: Partial<ThemeOut> = {}): ThemeOut {
  return {
    id,
    name,
    description: null,
    pain_point: false,
    pain_share: 0.1,
    vocal_flag: null,
    categories: {},
    evidence: [],
    record_count: 10,
    known_customers: 0,
    unknown_identity_records: 10,
    identity_coverage: 0,
    share: 0.1,
    sentiment: {},
    sources: { review: 10 },
    weekly: [],
    undated: 0,
    trend: "flat",
    ...over,
  };
}

const themes = [
  theme("t1", "Onboarding praise", { record_count: 30 }),
  theme("t2", "Checkout freezes", { record_count: 12, pain_point: true }),
];

const chat: ChatSessionOut = {
  id: "s1",
  title: "Why does checkout freeze?",
  created_at: "2026-12-06T10:00:00Z",
  last_active_at: "2026-12-06T10:00:00Z",
};

const answer: ChatAnswer = {
  kind: "answer",
  text: "Checkout freezes after customers tap Pay. It is a pain point with 12 records.",
  statements: [
    {
      index: 0,
      text: "Checkout freezes after customers tap Pay.",
      quote: "tap Pay",
      citations: [{ code: "E1", record_id: "r1" }],
    },
    {
      index: 1,
      text: "It is a pain point with 12 records.",
      quote: null,
      citations: [
        { code: "E1", record_id: "r1" },
        { code: "E2", record_id: "r2" },
      ],
    },
  ],
  evidence: [
    {
      code: "E1",
      record_id: "r1",
      text: "Checkout spins forever after I tap Pay.",
      source_type: "review",
      occurred_at: "2026-10-02T10:00:00Z",
      phrase: "tap Pay",
      cited: true,
    },
    {
      code: "E2",
      record_id: "r2",
      text: "The payment page froze twice today.",
      source_type: "ticket",
      occurred_at: null,
      phrase: null,
      cited: true,
    },
  ],
  chart: {
    kind: "counts",
    items: [
      { code: "T1", kind: "theme", id: "t2", label: "Checkout freezes", record_count: 12 },
      { code: "T2", kind: "theme", id: "t1", label: "Onboarding praise", record_count: 30 },
    ],
  },
  links: [{ code: "T1", kind: "theme", id: "t2", title: "Checkout freezes", rank: 2 }],
  insufficient: false,
  complete: true,
  incomplete_reason: null,
  removed: 0,
  tools: [
    {
      tool_name: "search_records",
      arguments: { query: "checkout freezes" },
      outcome: "ok",
      duration_ms: 41,
      records: 6,
      error: null,
    },
  ],
  model_calls: [
    { call_id: "CP-09/plan", outcome: "ok", ms: 1400, prompt_tokens: 1200, output_tokens: 40 },
    {
      call_id: "EMBED",
      outcome: "ok",
      ms: 30,
      model: "qwen3-embedding:0.6b",
      prompt_tokens: 14,
      output_tokens: null,
    },
    { call_id: "CP-09/answer", outcome: "ok", ms: 5200, prompt_tokens: 2400, output_tokens: 300 },
  ],
  tokens: {
    calls: 3,
    prompt_tokens: 3614,
    output_tokens: 340,
    uncounted: 0,
    parts: {},
  },
  timings: { total_ms: 7100, first_statement_ms: 4000 },
  model: "qwen3:4b",
};

function stored(question: string, reply: ChatAnswer): ChatMessageOut[] {
  return [
    {
      id: "m1",
      role: "user",
      content: question,
      status: "complete",
      insufficient: false,
      feedback: null,
      answer: null,
      created_at: "2026-12-06T10:00:00Z",
    },
    {
      id: "m2",
      role: "assistant",
      content: reply.text,
      status: reply.complete ? "complete" : "partial",
      insufficient: reply.insufficient,
      feedback: null,
      answer: reply,
      created_at: "2026-12-06T10:00:07Z",
    },
  ];
}

const urlOf = (input: RequestInfo | URL) =>
  typeof input === "string" ? input : input instanceof URL ? input.href : input.url;

const sse = (name: string, data: object) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`;

function handlers(over: Handlers = {}): Handlers {
  return {
    "/api/v1/health": () => json(healthyResponse),
    [`${WS}/priorities`]: () =>
      json({ run_id: "run-1", run_finished_at: null, default_effort_weeks: 2, items: [] }),
    [`${WS}/themes`]: () => json({ items: themes, next_cursor: null }),
    [`${WS}/requests`]: () => json({ items: [], next_cursor: null }),
    [`${WS}/chat/sessions`]: () => json({ items: [] }),
    ...over,
  };
}

describe("Assistant (IMP-64)", () => {
  it("suggests questions from the real themes and streams a checked, cited answer", async () => {
    let controller: ReadableStreamDefaultController<Uint8Array> | null = null;
    const push = (text: string, close = false) => {
      if (!controller) throw new Error("the answer stream has not started");
      controller.enqueue(new TextEncoder().encode(text));
      if (close) controller.close();
    };
    let history: ChatMessageOut[] = [];
    const encode = (text: string) => new TextEncoder().encode(text);
    const fetch = mockFetch(
      handlers({
        [`${WS}/chat/sessions`]: (_p, init) =>
          init?.method === "POST" ? json(chat, 201) : json({ items: history.length ? [chat] : [] }),
        [`${WS}/chat/sessions/s1/messages`]: (_p, init) => {
          if (init?.method !== "POST") return json({ items: history });
          const body = new ReadableStream<Uint8Array>({
            start(c) {
              controller = c;
              c.enqueue(encode(sse("status", { phase: "tool", label: "Searching records" })));
            },
          });
          return new Response(body, { headers: { "content-type": "text/event-stream" } });
        },
        [`${WS}/chat/messages/m2/feedback`]: () => new Response(null, { status: 204 }),
        [`${WS}/feedback/r1`]: () => apiError(404, "not_found", "Not found."),
      }),
    );
    await renderSignedIn("/assistant");

    const starters = await screen.findByRole("list", { name: "Suggested questions" });
    expect(
      within(starters)
        .getAllByRole("button")
        .map((b) => b.textContent),
    ).toEqual([
      "Why are customers unhappy about “Checkout freezes”?",
      "What are customers saying about “Onboarding praise”?",
      "Compare “Onboarding praise” and “Checkout freezes”.",
    ]);
    await userEvent.click(
      within(starters).getByRole("button", {
        name: "Why are customers unhappy about “Checkout freezes”?",
      }),
    );

    // Live: the step, then a statement as soon as it passed the checks.
    expect(await screen.findByText("Searching records…")).toBeInTheDocument();
    const ask = fetch.mock.calls.find(
      ([url, init]) => urlOf(url).endsWith("/s1/messages") && init?.method === "POST",
    );
    expect(jsonBody(ask?.[1])).toEqual({
      content: "Why are customers unhappy about “Checkout freezes”?",
    });
    push(sse("statement", answer.statements[0] as object));
    expect(
      await screen.findByText(/Checkout freezes after customers tap Pay\./),
    ).toBeInTheDocument();

    history = stored("Why are customers unhappy about “Checkout freezes”?", answer);
    push(sse("answer", { ...answer, message_id: "m2" }), true);

    // Stored: claims with chips, quotes with the cited phrase marked, chart, links, trace.
    const card = (await screen.findByText("Evidence")).closest("article");
    if (!card) throw new Error("no answer card");
    expect(within(card).getAllByRole("button", { name: "Open quote 1" })).toHaveLength(2);
    expect(within(card).getByRole("button", { name: "Open quote 2" })).toBeInTheDocument();
    expect(within(card).getByText("tap Pay", { selector: "mark" })).toBeInTheDocument();
    expect(within(card).getByText(/Quote 1 ·/)).toBeInTheDocument();
    expect(within(card).getByText("Records per item")).toBeInTheDocument();
    expect(within(card).getByText("30")).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: /Theme Checkout freezes/ })).toHaveAttribute(
      "href",
      "/themes?theme=t2",
    );
    expect(within(card).getByRole("link", { name: "Priority #2" })).toHaveAttribute(
      "href",
      "/priorities?item=t2",
    );
    await userEvent.click(within(card).getByText("How this answer was built"));
    expect(within(card).getByText("Searched records")).toBeInTheDocument();
    expect(within(card).getByText(/2 statements passed the checks/)).toHaveTextContent(
      "Model tokens: 3,614 in, 340 out over 3 calls.",
    );
    expect(within(card).getByText(/Embedded a search phrase/)).toHaveTextContent(
      "Embedded a search phrase (EMBED, qwen3-embedding:0.6b): done, 30 ms, 14 tokens in",
    );
    expect(screen.queryByText("Searching records…")).toBeNull();
    expect(screen.getByRole("button", { name: "Why does checkout freeze?" })).toHaveAttribute(
      "aria-current",
      "page",
    );

    await userEvent.click(within(card).getByRole("button", { name: /Helpful/ }));
    await waitFor(() => {
      const sent = fetch.mock.calls.find(([url]) => urlOf(url).endsWith("/m2/feedback"));
      expect(jsonBody(sent?.[1])).toEqual({ feedback: "helpful" });
    });
    const [openFirst] = within(card).getAllByRole("button", { name: "Open record" });
    if (!openFirst) throw new Error("no quote card");
    await userEvent.click(openFirst);
    await waitFor(() => {
      expect(fetch.mock.calls.some(([url]) => urlOf(url).endsWith("/feedback/r1"))).toBe(true);
    });
  });

  it("says plainly when the evidence is not there, and marks removed or cut answers", async () => {
    const insufficient: ChatAnswer = {
      ...answer,
      kind: "insufficient",
      text: "Not enough evidence in this workspace to answer that.",
      statements: [],
      evidence: answer.evidence.map((e) => ({ ...e, cited: false, phrase: null })),
      chart: null,
      links: [],
      insufficient: true,
      removed: 1,
    };
    const partial: ChatAnswer = { ...answer, complete: false, incomplete_reason: "deadline" };
    mockFetch(
      handlers({
        [`${WS}/chat/sessions`]: () => json({ items: [chat] }),
        [`${WS}/chat/sessions/s1/messages`]: () =>
          json({
            items: [
              ...stored("Do people like the logo?", insufficient),
              ...stored("Why does checkout freeze?", partial).map((m) => ({
                ...m,
                id: `${m.id}b`,
              })),
            ],
          }),
      }),
    );
    await renderSignedIn("/assistant?session=s1");
    expect(
      await screen.findByText("Not enough evidence in this workspace to answer that."),
    ).toBeInTheDocument();
    expect(screen.getByText("Closest records found")).toBeInTheDocument();
    expect(screen.getByText("1 statement removed: failed the checks")).toBeInTheDocument();
    expect(screen.getByText("Incomplete: time limit reached")).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Suggested questions" })).toBeNull();
  });

  it("explains a busy conversation and an unavailable model", async () => {
    let reply = () => apiError(409, "conflict", "The previous question is still running.");
    mockFetch(
      handlers({
        [`${WS}/chat/sessions`]: () => json({ items: [chat] }),
        [`${WS}/chat/sessions/s1/messages`]: (_p, init) =>
          init?.method === "POST" ? reply() : json({ items: [] }),
      }),
    );
    await renderSignedIn("/assistant?session=s1");
    const box = await screen.findByLabelText("Ask about this workspace");
    await userEvent.type(box, "Why does checkout freeze?{Enter}");
    expect(await screen.findByText("The previous question is still running")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Try again/ })).toBeNull();

    reply = () => apiError(503, "model_unavailable", "AI is unavailable right now.");
    await userEvent.type(box, "Why does checkout freeze?{Enter}");
    expect(await screen.findByText("The answer could not be written")).toBeInTheDocument();
    expect(screen.getByText(/Check that Ollama is running/)).toBeInTheDocument();
  });

  it("lets a Viewer ask, and waits for an analysis before offering anything", async () => {
    mockFetch(
      handlers({
        "/api/v1/auth/me": () =>
          json({
            ...signedInMe,
            memberships: [{ ...signedInMe.memberships[0], role: "viewer" }],
          }),
      }),
    );
    const view = await renderSignedIn("/assistant");
    expect(await screen.findByLabelText("Ask about this workspace")).toBeEnabled();
    view.unmount();

    mockFetch(
      handlers({
        [`${WS}/priorities`]: () =>
          json({ run_id: null, run_finished_at: null, default_effort_weeks: 2, items: [] }),
      }),
    );
    await renderSignedIn("/assistant");
    expect(await screen.findByText("No analysis yet")).toBeInTheDocument();
    expect(screen.queryByLabelText("Ask about this workspace")).toBeNull();
  });

  it("lists the 8 most recent conversations, keeping the open one, until asked for all", () => {
    const items = Array.from({ length: 12 }, (_, i) => ({ id: `s${String(i)}` }));
    expect(recentFirst(items, null, false).map((s) => s.id)).toEqual(
      items.slice(0, 8).map((s) => s.id),
    );
    expect(
      recentFirst(items, "s10", false)
        .map((s) => s.id)
        .at(-1),
    ).toBe("s10");
    expect(recentFirst(items, "s2", false)).toHaveLength(8);
    expect(recentFirst(items, null, true)).toHaveLength(12);
  });
});

describe("Assistant on every page (IMP-81)", () => {
  it("opens from any page, answers there and keeps the conversation", async () => {
    window.localStorage.removeItem(`elucis.assistantSession.${workspaceId}`);
    const typed: ChatAnswer = { ...answer, read_as: [{ typed: "chekout", read: "checkout" }] };
    let history: ChatMessageOut[] = [];
    const fetch = mockFetch(
      handlers({
        [`${WS}/chat/sessions`]: (_p, init) =>
          init?.method === "POST" ? json(chat, 201) : json({ items: history.length ? [chat] : [] }),
        [`${WS}/chat/sessions/s1/messages`]: (_p, init) => {
          if (init?.method !== "POST") return json({ items: history });
          history = stored("Why does chekout freeze?", typed);
          return new Response(sse("answer", { ...typed, message_id: "m2" }), {
            headers: { "content-type": "text/event-stream" },
          });
        },
      }),
    );
    const view = await renderSignedIn("/themes");
    const open = await screen.findByRole("button", { name: "Ask Elucis" });
    await userEvent.click(open);
    const panel = await screen.findByRole("dialog", { name: "Ask Elucis" });
    expect(open).toHaveAttribute("aria-expanded", "true");
    expect(
      await within(panel).findByRole("list", { name: "Suggested questions" }),
    ).toBeInTheDocument();

    const box = within(panel).getByLabelText("Ask about this workspace");
    await userEvent.type(box, "Why does chekout freeze?{Enter}");
    expect(
      await within(panel).findByText(/Checkout freezes after customers tap Pay\./),
    ).toBeInTheDocument();
    expect(within(panel).getByText(/^Read as:/)).toHaveTextContent(
      "Read as: Why does checkout freeze?",
    );
    await userEvent.click(within(panel).getByText("How this answer was built"));
    expect(within(panel).getByText(/the closest names in this workspace/)).toHaveTextContent(
      "Read the question with “chekout” as “checkout”",
    );
    expect(window.localStorage.getItem(`elucis.assistantSession.${workspaceId}`)).toBe("s1");
    expect(within(panel).getByRole("link", { name: /Full page/ })).toHaveAttribute(
      "href",
      "/assistant",
    );

    await userEvent.click(within(panel).getByRole("button", { name: "Close the Assistant" }));
    expect(open).toHaveAttribute("aria-expanded", "false");
    view.unmount();

    // After a reload the panel reopens the same conversation.
    await renderSignedIn("/priorities");
    await userEvent.click(await screen.findByRole("button", { name: "Ask Elucis" }));
    const again = await screen.findByRole("dialog", { name: "Ask Elucis" });
    expect(
      await within(again).findByText(/Checkout freezes after customers tap Pay\./),
    ).toBeInTheDocument();
    expect(within(again).getByLabelText("Conversation")).toHaveValue("s1");
    expect(
      fetch.mock.calls.filter(
        ([url, init]) => urlOf(url).endsWith("/chat/sessions") && init?.method === "POST",
      ),
    ).toHaveLength(1);
  });

  it("is not offered on the Assistant page, and forgets a conversation that is gone", async () => {
    mockFetch(handlers());
    const view = await renderSignedIn("/assistant");
    expect(await screen.findByLabelText("Ask about this workspace")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ask Elucis" })).toBeNull();
    view.unmount();

    window.localStorage.setItem(`elucis.assistantSession.${workspaceId}`, "gone");
    mockFetch(handlers());
    await renderSignedIn("/themes");
    await userEvent.click(await screen.findByRole("button", { name: "Ask Elucis" }));
    const panel = await screen.findByRole("dialog", { name: "Ask Elucis" });
    expect(
      await within(panel).findByRole("list", { name: "Suggested questions" }),
    ).toBeInTheDocument();
    expect(within(panel).getByLabelText("Conversation")).toHaveValue("");
  });

  it("shows why it cannot answer: no analysis, or the data could not load", async () => {
    mockFetch(
      handlers({
        [`${WS}/priorities`]: () =>
          json({ run_id: null, run_finished_at: null, default_effort_weeks: 2, items: [] }),
      }),
    );
    const view = await renderSignedIn("/themes");
    await userEvent.click(await screen.findByRole("button", { name: "Ask Elucis" }));
    const panel = await screen.findByRole("dialog", { name: "Ask Elucis" });
    expect(await within(panel).findByText(/run it first/)).toBeInTheDocument();
    expect(within(panel).queryByLabelText("Ask about this workspace")).toBeNull();
    view.unmount();

    mockFetch(
      handlers({ [`${WS}/chat/sessions`]: () => apiError(500, "internal", "Server error.") }),
    );
    await renderSignedIn("/themes");
    await userEvent.click(await screen.findByRole("button", { name: "Ask Elucis" }));
    const failed = await screen.findByRole("dialog", { name: "Ask Elucis" });
    expect(await within(failed).findByText("The assistant could not load")).toBeInTheDocument();
  });
});
