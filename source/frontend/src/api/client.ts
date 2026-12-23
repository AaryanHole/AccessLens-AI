import type { ApiErrorPayload } from "./types";

const configuredBase = import.meta.env.VITE_API_BASE_URL?.trim();
const API_BASE = (configuredBase && configuredBase.length > 0 ? configuredBase : "/api/v1").replace(
  /\/$/,
  "",
);

/**
 * Swagger UI URL. FastAPI serves the docs at `<server root>/docs`, not under
 * the `/api/v1` prefix, so the API prefix is removed from the configured base.
 * A path-only base stays same-origin (the Vite dev and preview proxies forward
 * `/docs` to the backend); an absolute base keeps its own origin.
 */
function resolveDocsUrl(base: string): string {
  const root = base.replace(/\/api\/v1$/i, "").replace(/\/$/, "");
  return `${root}/docs`;
}

export const API_DOCS_URL = resolveDocsUrl(API_BASE);

export class ApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly requestId: string | null;
  readonly details: Record<string, unknown> | null;

  constructor(
    message: string,
    code: string,
    status: number,
    requestId: string | null,
    details: Record<string, unknown> | null = null,
  ) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
    this.requestId = requestId;
    this.details = details;
  }
}

/** Turn any thrown value into an ApiError, preserving aborts as-is. */
export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error;
  if (error instanceof DOMException && error.name === "AbortError") throw error;
  const message = error instanceof Error ? error.message : "Unable to reach the API.";
  return new ApiError(message, "NETWORK_ERROR", 0, null);
}

interface RequestOptions {
  signal?: AbortSignal;
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  body?: unknown;
}

async function ensureOk(response: Response): Promise<void> {
  if (response.ok) return;
  let payload: ApiErrorPayload | null = null;
  try {
    payload = (await response.json()) as ApiErrorPayload;
  } catch {
    payload = null;
  }
  const error = payload?.error;
  throw new ApiError(
    error?.message ?? `Request failed with status ${response.status}.`,
    error?.code ?? "HTTP_ERROR",
    response.status,
    error?.request_id ?? response.headers.get("x-request-id"),
    error?.details ?? null,
  );
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: options.method ?? "GET",
    signal: options.signal,
    headers: {
      Accept: "application/json",
      ...(options.body === undefined ? {} : { "Content-Type": "application/json" }),
    },
    ...(options.body === undefined ? {} : { body: JSON.stringify(options.body) }),
  });

  await ensureOk(response);

  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  base: API_BASE,
  get: <T>(path: string, signal?: AbortSignal) => request<T>(path, { signal }),
  post: <T>(path: string, body?: unknown) => request<T>(path, { method: "POST", body }),
  patch: <T>(path: string, body?: unknown) => request<T>(path, { method: "PATCH", body }),
  delete: <T>(path: string) => request<T>(path, { method: "DELETE" }),
  /** Fetch a document (the demo preview) instead of JSON. */
  text: async (path: string, signal?: AbortSignal): Promise<string> => {
    const response = await fetch(`${API_BASE}${path}`, {
      signal,
      headers: { Accept: "text/html" },
    });
    await ensureOk(response);
    return response.text();
  },
};
