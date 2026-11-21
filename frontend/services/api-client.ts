import { readCookie } from "@/lib/cookies";
import type { ApiErrorDetail } from "@/types";

export const API_BASE = "/api/v1";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: ApiErrorDetail[] | null = null,
    public requestId: string | null = null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"]);
const CSRF_EXEMPT = ["/auth/login", "/auth/register"];
const NO_REFRESH = ["/auth/login", "/auth/register", "/auth/refresh"];

/** Removes the readable `logged_in` hint so the edge proxy does not bounce /login back to the app. */
export function clearSessionHint() {
  if (typeof document !== "undefined") document.cookie = "logged_in=; Max-Age=0; path=/";
}

let sessionExpiredHandler: () => void = () => {
  clearSessionHint();
  // Intentional hard navigation: drops all in-memory client state along with the dead session.
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination
  if (typeof window !== "undefined") window.location.href = "/login?expired=1";
};
export function setSessionExpiredHandler(handler: () => void) {
  sessionExpiredHandler = handler;
}

export interface RequestOptions {
  method?: string;
  body?: unknown;
  query?: Record<string, string | number | boolean | null | undefined>;
  signal?: AbortSignal;
  headers?: Record<string, string>;
}

function buildUrl(path: string, query?: RequestOptions["query"]): string {
  const url = `${API_BASE}${path}`;
  if (!query) return url;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
  }
  const qs = params.toString();
  return qs ? `${url}?${qs}` : url;
}

function doFetch(path: string, opts: RequestOptions): Promise<Response> {
  const method = (opts.method ?? "GET").toUpperCase();
  const headers: Record<string, string> = { Accept: "application/json", ...opts.headers };
  // A FormData body (file upload) must NOT get a JSON content type: the browser sets the multipart boundary itself.
  const isForm = typeof FormData !== "undefined" && opts.body instanceof FormData;
  if (opts.body !== undefined && !isForm) headers["Content-Type"] = "application/json";
  if (UNSAFE.has(method) && !CSRF_EXEMPT.includes(path)) {
    const csrf = readCookie("csrf_token");
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }
  return fetch(buildUrl(path, opts.query), {
    method,
    headers,
    credentials: "same-origin",
    body: opts.body === undefined ? undefined : isForm ? (opts.body as FormData) : JSON.stringify(opts.body),
    signal: opts.signal,
  });
}

/** Single-flight refresh: concurrent 401s share one POST /auth/refresh. */
let refreshInFlight: Promise<boolean> | null = null;
export function refreshSession(): Promise<boolean> {
  if (!refreshInFlight) {
    refreshInFlight = doFetch("/auth/refresh", { method: "POST" })
      .then((res) => res.ok)
      .catch(() => false)
      .finally(() => {
        refreshInFlight = null;
      });
  }
  return refreshInFlight;
}

export async function toApiError(res: Response): Promise<ApiError> {
  let code = "http_error";
  let message = `Request failed (${res.status})`;
  let details: ApiErrorDetail[] | null = null;
  let requestId: string | null = null;
  try {
    const body = await res.json();
    if (body?.error) {
      code = body.error.code ?? code;
      message = body.error.message ?? message;
      details = body.error.details ?? null;
      requestId = body.error.request_id ?? null;
    }
  } catch {
    /* non-JSON error body */
  }
  return new ApiError(res.status, code, message, details, requestId);
}

/**
 * Performs a request with CSRF header + one transparent refresh-and-retry on an expired session.
 * Resolves with the raw Response when it is ok; throws ApiError otherwise.
 */
export async function request(path: string, opts: RequestOptions = {}): Promise<Response> {
  let res = await doFetch(path, opts);
  if (res.status === 401 && !NO_REFRESH.includes(path)) {
    const refreshed = await refreshSession();
    if (refreshed) res = await doFetch(path, opts);
    if (res.status === 401) {
      sessionExpiredHandler();
      throw await toApiError(res);
    }
  }
  if (!res.ok) throw await toApiError(res);
  return res;
}

export async function apiJson<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const res = await request(path, opts);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}
