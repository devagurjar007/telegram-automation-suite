/**
 * Typed fetch wrapper for FastAPI backend using same-origin HttpOnly session cookies
 * and automatic X-CSRF-Token header attachment on mutating requests.
 */

const BASE = "/api/v1";

function readCookie(name: string): string {
  if (typeof document === "undefined") return "";
  const match = document.cookie.match(new RegExp("(?:^|; )" + name + "=([^;]*)"));
  return match ? decodeURIComponent(match[1]) : "";
}

let inMemoryCsrf = "";

export function setCsrfToken(token: string) {
  inMemoryCsrf = token;
}

export class ApiError extends Error {
  status: number;
  requestId?: string;
  constructor(message: string, status: number, requestId?: string) {
    super(message);
    this.status = status;
    this.requestId = requestId;
  }
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const method = (options.method || "GET").toUpperCase();
  const headers: Record<string, string> = {
    ...(options.headers as Record<string, string> | undefined),
  };

  if (options.body && !(options.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
  }

  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrf = inMemoryCsrf || readCookie("tg_csrf_token");
    if (csrf) {
      headers["X-CSRF-Token"] = csrf;
    }
  }

  const res = await fetch(`${BASE}${path}`, {
    ...options,
    method,
    headers,
    credentials: "include",
    cache: "no-store",
  });

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    let requestId: string | undefined;
    try {
      const data = await res.json();
      message = typeof data.error === "string" ? data.error : message;
      requestId = data.request_id;
    } catch {
      // ignore non-json errors
    }
    throw new ApiError(message, res.status, requestId);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}
