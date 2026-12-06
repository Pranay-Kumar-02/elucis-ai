/**
 * Minimal typed HTTP client for the FastAPI backend (/api/v1).
 *
 * - Every non-2xx response is parsed as the backend error envelope
 *   `{ error: { code, message, details, request_id } }` (D09 section 2) and thrown as ApiError.
 * - Credentials are sent so the HttpOnly session cookie travels with every request; unsafe
 *   methods add the X-CSRF-Token header from GET /auth/me (D09 section 1).
 * - Requests time out (default 15 s) and can be cancelled through an AbortSignal.
 */
import { env } from "@/lib/env";

export const API_PREFIX = "/api/v1";

export interface ErrorDetail {
  field: string;
  issue: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: ErrorDetail[];
  readonly requestId: string | null;

  constructor(
    status: number,
    code: string,
    message: string,
    details: ErrorDetail[] = [],
    requestId: string | null = null,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }
}

interface ErrorEnvelope {
  error: { code: string; message: string; details?: ErrorDetail[]; request_id?: string | null };
}

function isErrorEnvelope(value: unknown): value is ErrorEnvelope {
  if (typeof value !== "object" || value === null || !("error" in value)) return false;
  const { error } = value;
  return typeof error === "object" && error !== null && "code" in error && "message" in error;
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: BodyInit | object;
  signal?: AbortSignal;
  timeoutMs?: number;
  /** Treat these non-2xx statuses as a normal response (for example 503 from /health). */
  acceptStatuses?: readonly number[];
  /** Extra request headers, for example Idempotency-Key. */
  headers?: Record<string, string>;
}

const UNSAFE_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

/** The session's CSRF token. Kept in memory only; GET /auth/me returns it again on reload. */
let csrfToken: string | null = null;

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

export function apiUrl(path: string): string {
  const clean = path.startsWith("/") ? path : `/${path}`;
  return `${env.apiBaseUrl}${API_PREFIX}${clean}`;
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const {
    method = "GET",
    body,
    signal,
    timeoutMs = 15_000,
    acceptStatuses = [],
    headers: extraHeaders = {},
  } = options;
  const headers = new Headers({ Accept: "application/json", ...extraHeaders });
  if (csrfToken && UNSAFE_METHODS.has(method)) headers.set("X-CSRF-Token", csrfToken);
  let payload: BodyInit | undefined;
  if (body instanceof FormData || typeof body === "string" || body instanceof Blob) {
    payload = body;
  } else if (body !== undefined) {
    headers.set("Content-Type", "application/json");
    payload = JSON.stringify(body);
  }

  const timeout = AbortSignal.timeout(timeoutMs);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;

  let response: Response;
  try {
    response = await fetch(apiUrl(path), {
      method,
      headers,
      body: payload ?? null,
      credentials: "include",
      signal: combined,
    });
  } catch (cause) {
    if (timeout.aborted) {
      throw new ApiError(0, "timeout", "The server did not respond in time.");
    }
    if (signal?.aborted) throw cause;
    throw new ApiError(0, "network_error", "The server could not be reached.");
  }

  const requestId = response.headers.get("x-request-id");
  const text = await response.text();
  let data: unknown = null;
  if (text !== "") {
    try {
      data = JSON.parse(text) as unknown;
    } catch {
      data = null;
    }
  }

  if (response.ok || acceptStatuses.includes(response.status)) {
    return data as T;
  }
  if (isErrorEnvelope(data)) {
    const { code, message, details, request_id } = data.error;
    throw new ApiError(response.status, code, message, details ?? [], request_id ?? requestId);
  }
  throw new ApiError(
    response.status,
    "unexpected_response",
    `Unexpected response (HTTP ${response.status}).`,
    [],
    requestId,
  );
}

/** One Server-Sent Event: its name and parsed JSON data. */
export interface StreamEvent {
  event: string;
  data: unknown;
}

/**
 * POST a JSON body and read the Server-Sent Events reply as it arrives (the assistant,
 * API-76). A non-2xx reply is thrown as ApiError like any other request; comment lines
 * (keep-alives) are skipped. There is no client timeout: the server's deadline bounds it.
 */
export async function apiEventStream(
  path: string,
  body: object,
  onEvent: (event: StreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const headers = new Headers({ Accept: "text/event-stream", "Content-Type": "application/json" });
  if (csrfToken) headers.set("X-CSRF-Token", csrfToken);
  let response: Response;
  try {
    response = await fetch(apiUrl(path), {
      method: "POST",
      headers,
      body: JSON.stringify(body),
      credentials: "include",
      signal: signal ?? null,
    });
  } catch (cause) {
    if (signal?.aborted) throw cause;
    throw new ApiError(0, "network_error", "The server could not be reached.");
  }
  const requestId = response.headers.get("x-request-id");
  if (!response.ok || !response.body) {
    const text = await response.text();
    let data: unknown;
    try {
      data = JSON.parse(text) as unknown;
    } catch {
      data = null;
    }
    if (isErrorEnvelope(data)) {
      const { code, message, details, request_id } = data.error;
      throw new ApiError(response.status, code, message, details ?? [], request_id ?? requestId);
    }
    throw new ApiError(
      response.status,
      "unexpected_response",
      `Unexpected response (HTTP ${String(response.status)}).`,
      [],
      requestId,
    );
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  const flush = (block: string) => {
    let name = "message";
    const data: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith("event: ")) name = line.slice(7);
      else if (line.startsWith("data: ")) data.push(line.slice(6));
    }
    if (data.length > 0) onEvent({ event: name, data: JSON.parse(data.join("\n")) as unknown });
  };
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value.replaceAll("\r\n", "\n");
    let end = buffer.indexOf("\n\n");
    while (end >= 0) {
      flush(buffer.slice(0, end));
      buffer = buffer.slice(end + 2);
      end = buffer.indexOf("\n\n");
    }
  }
  if (buffer.trim()) flush(buffer);
}
