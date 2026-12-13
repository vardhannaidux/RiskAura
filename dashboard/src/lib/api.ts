// Small fetch wrapper shared by every page: base URLs from env, JWT from localStorage.
import { type Session, useAuthStore } from "@/store/auth";
import { backendUrl } from "@/lib/config";

export const API_URL =
  backendUrl("/api/gateway") ?? (import.meta.env.VITE_API_URL as string | undefined) ?? "http://localhost:8000";
export const ATTACK_API_URL =
  backendUrl("/api/attack") ?? (import.meta.env.VITE_ATTACK_API_URL as string | undefined) ?? "http://localhost:8006";

// Session state lives in the Zustand auth store (store/auth.ts); these helpers keep the older call sites working.
export type { Session } from "@/store/auth";
export { decodeSession } from "@/store/auth";

export function getToken(): string | null {
  return useAuthStore.getState().token;
}

/** Store (or clear) the JWT; every component reading the auth store updates at once. */
export function setToken(token: string | null, reason?: "expired" | "signed-out" | "unauthorized"): void {
  useAuthStore.getState().setToken(token, reason ?? (token ? null : "signed-out"));
}

/** The current JWT; re-renders the caller whenever it changes. */
export function useToken(): string | null {
  return useAuthStore((s) => s.token);
}

/** Signed-in user (or null), kept in step with sign-in and sign-out anywhere in the app. */
export function useSession(): Session | null {
  return useAuthStore((s) => s.session);
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function apiFetch<T>(base: string, path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const res = await fetch(`${base}${path}`, { ...init, headers });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body?.detail === "string" ? body.detail : JSON.stringify(body?.detail ?? body);
    } catch {
      /* non-JSON error body */
    }
    if (res.status === 401) setToken(null, "unauthorized");
    throw new ApiError(res.status, detail || `HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}

export async function login(base: string, username: string, password: string): Promise<string> {
  const r = await apiFetch<{ access_token: string }>(base, "/v1/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
  setToken(r.access_token);
  return r.access_token;
}
