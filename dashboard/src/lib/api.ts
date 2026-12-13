// Small fetch wrapper shared by every page: base URLs from env, JWT from localStorage.
import { useSyncExternalStore } from "react";
import { backendUrl } from "@/lib/config";

export const API_URL =
  backendUrl("/api/gateway") ?? (import.meta.env.VITE_API_URL as string | undefined) ?? "http://localhost:8000";
export const ATTACK_API_URL =
  backendUrl("/api/attack") ?? (import.meta.env.VITE_ATTACK_API_URL as string | undefined) ?? "http://localhost:8006";

const TOKEN_KEY = "riskaura.token";

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

const listeners = new Set<() => void>();

/** Store (or clear) the JWT and tell every subscribed component, so the whole app signs in/out at once. */
export function setToken(token: string | null): void {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
  listeners.forEach((l) => l());
}

export function subscribeToken(listener: () => void): () => void {
  listeners.add(listener);
  const onStorage = (e: StorageEvent) => e.key === TOKEN_KEY && listener();   // other tabs
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", onStorage);
  };
}

/** The current JWT; re-renders the caller whenever it changes. */
export function useToken(): string | null {
  return useSyncExternalStore(subscribeToken, getToken, () => null);
}

export interface Session {
  username: string;
  role: string;
  expiresAt: number | null;   // ms since epoch
}

/** Read the (unverified) claims of a JWT for display only; the services verify it. */
export function decodeSession(token: string | null, now = Date.now()): Session | null {
  if (!token) return null;
  try {
    const part = token.split(".")[1];
    const json = JSON.parse(atob(part.replace(/-/g, "+").replace(/_/g, "/")));
    const expiresAt = typeof json.exp === "number" ? json.exp * 1000 : null;
    if (expiresAt !== null && expiresAt <= now) return null;
    return { username: String(json.sub ?? "?"), role: String(json.role ?? "viewer"), expiresAt };
  } catch {
    return null;
  }
}

/** Signed-in user (or null), kept in step with sign-in and sign-out anywhere in the app. */
export function useSession(): Session | null {
  return decodeSession(useToken());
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
    if (res.status === 401) setToken(null);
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
