/** Centralized HTTP client for the AEGIS Django backend (HttpOnly Session + CSRF). */

// Default to same-origin `/api/v1` (proxied by Vite to 127.0.0.1:8000 in dev) so
// HttpOnly sessionid and csrftoken cookies persist across localhost and 127.0.0.1.
const DEFAULT_API_BASE = "/api/v1";

function normalizeApiBaseUrl(raw?: string): string {
  const trimmed = (raw || "").trim().replace(/\/+$/, "");
  if (!trimmed) return DEFAULT_API_BASE;
  if (/^https?:\/\//i.test(trimmed)) {
    return trimmed.endsWith("/api/v1") ? trimmed : `${trimmed}/api/v1`;
  }
  return trimmed;
}

export const API_BASE_URL: string = normalizeApiBaseUrl(
  import.meta.env.VITE_API_BASE_URL
);

// In-memory CSRF token cache (updated after /auth/me, /auth/login, /auth/register).
// Never stored in localStorage.
let cachedCsrfToken: string | null = null;

export class ApiError extends Error {
  status: number;
  code?: string;
  details?: unknown;

  constructor(message: string, status: number, code?: string, details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

function getCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie
    .split("; ")
    .find((row) => row.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.split("=")[1]) : null;
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const url = `${API_BASE_URL}${normalizedPath}`;

  const method = (options.method || "GET").toUpperCase();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((options.headers as Record<string, string>) || {}),
  };

  if (method !== "GET" && method !== "HEAD" && method !== "OPTIONS") {
    const csrfToken = getCookie("csrftoken") || cachedCsrfToken;
    if (csrfToken) {
      headers["X-CSRFToken"] = csrfToken;
    }
  }

  let response: Response;
  try {
    response = await fetch(url, {
      ...options,
      credentials: "include",
      cache: "no-store",
      headers,
    });
  } catch {
    throw new ApiError(
      "Unable to reach the AEGIS backend server.",
      0,
      "NETWORK_UNREACHABLE"
    );
  }

  let data: unknown = null;
  const text = await response.text();
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { message: text };
    }
  }

  // Capture rotated CSRF token returned by Django auth endpoints
  if (data && typeof data === "object" && "csrf_token" in data) {
    const token = (data as Record<string, unknown>).csrf_token;
    if (typeof token === "string" && token.length > 0) {
      cachedCsrfToken = token;
    }
  }

  if (!response.ok) {
    const errObj = data as Record<string, unknown> | null;
    const nestedErr = errObj?.error as Record<string, unknown> | undefined;
    const message =
      (nestedErr?.message as string) ||
      (errObj?.detail as string) ||
      (errObj?.message as string) ||
      `Request failed with HTTP ${response.status}`;
    const code = (nestedErr?.code as string) || undefined;
    throw new ApiError(message, response.status, code, errObj);
  }

  return data as T;
}
