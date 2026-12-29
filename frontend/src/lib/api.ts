const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001/api/v1").replace(/\/$/, "");

const ACCESS_KEY = "dentist_access";
const REFRESH_KEY = "dentist_refresh";

function isBrowser(): boolean {
  return typeof window !== "undefined";
}

export function getAccessToken(): string | null {
  if (!isBrowser()) return null;
  return window.localStorage.getItem(ACCESS_KEY);
}

export function getRefreshToken(): string | null {
  if (!isBrowser()) return null;
  return window.localStorage.getItem(REFRESH_KEY);
}

export function setTokens(access: string, refresh?: string | null): void {
  if (!isBrowser()) return;
  window.localStorage.setItem(ACCESS_KEY, access);
  if (refresh) window.localStorage.setItem(REFRESH_KEY, refresh);
}

export function clearTokens(): void {
  if (!isBrowser()) return;
  window.localStorage.removeItem(ACCESS_KEY);
  window.localStorage.removeItem(REFRESH_KEY);
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

function extractMessage(data: unknown): string {
  if (!data) return "خطای ناشناخته رخ داد.";
  if (typeof data === "string") return data;
  const obj = data as Record<string, unknown>;
  if (typeof obj.detail === "string") return obj.detail;
  if (Array.isArray(obj.detail)) return String(obj.detail[0]);
  const firstKey = Object.keys(obj)[0];
  if (firstKey) {
    const val = obj[firstKey];
    if (Array.isArray(val)) return String(val[0]);
    if (typeof val === "string") return val;
  }
  return "خطا در ارتباط با سرور.";
}

async function parseBody(res: Response): Promise<unknown> {
  const text = await res.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

async function refreshAccessToken(): Promise<string | null> {
  const refresh = getRefreshToken();
  if (!refresh) return null;
  const res = await fetch(`${API_BASE}/auth/token/refresh/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh }),
  });
  if (!res.ok) {
    clearTokens();
    return null;
  }
  const data = (await parseBody(res)) as { access?: string; refresh?: string } | null;
  if (data?.access) {
    setTokens(data.access, data.refresh ?? null);
    return data.access;
  }
  return null;
}

interface ApiOptions {
  method?: string;
  body?: unknown;
  auth?: boolean;
  headers?: Record<string, string>;
}

export async function apiFetch<T = unknown>(path: string, options: ApiOptions = {}): Promise<T> {
  const { method = "GET", body, auth = true, headers = {} } = options;

  const doRequest = async (token: string | null) => {
    const h: Record<string, string> = { Accept: "application/json", ...headers };
    if (body !== undefined) h["Content-Type"] = "application/json";
    if (token && auth) h["Authorization"] = `Bearer ${token}`;
    return fetch(`${API_BASE}${path}`, {
      method,
      headers: h,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  };

  let token = auth ? getAccessToken() : null;
  let res = await doRequest(token);

  if (res.status === 401 && auth && getRefreshToken()) {
    const newToken = await refreshAccessToken();
    if (newToken) {
      token = newToken;
      res = await doRequest(token);
    }
  }

  const data = await parseBody(res);
  if (!res.ok) {
    throw new ApiError(extractMessage(data), res.status);
  }
  return data as T;
}

export function apiGet<T = unknown>(path: string, auth = true): Promise<T> {
  return apiFetch<T>(path, { method: "GET", auth });
}

export function apiPost<T = unknown>(path: string, body: unknown = {}, auth = true): Promise<T> {
  return apiFetch<T>(path, { method: "POST", body, auth });
}
