import { create } from "zustand";

// Authentication state. The JWT lives in localStorage (the backend issues bearer tokens, not HTTP-only
// cookies). Claims are decoded for display only; every service verifies the token itself.

export type Role = "viewer" | "analyst" | "admin";
const RANK: Record<Role, number> = { viewer: 1, analyst: 2, admin: 3 };
const TOKEN_KEY = "riskaura.token";

export interface Session {
  username: string;
  role: Role;
  expiresAt: number | null;
}

export function decodeSession(token: string | null, now = Date.now()): Session | null {
  if (!token) return null;
  try {
    const part = token.split(".")[1];
    const json = JSON.parse(atob(part.replace(/-/g, "+").replace(/_/g, "/")));
    const expiresAt = typeof json.exp === "number" ? json.exp * 1000 : null;
    if (expiresAt !== null && expiresAt <= now) return null;
    const role = (["viewer", "analyst", "admin"].includes(json.role) ? json.role : "viewer") as Role;
    return { username: String(json.sub ?? "?"), role, expiresAt };
  } catch {
    return null;
  }
}

/** True when `role` is at least `needed` (viewer < analyst < admin). UI only; the API enforces it too. */
export function hasRole(role: Role | undefined, needed: Role): boolean {
  return !!role && RANK[role] >= RANK[needed];
}

interface AuthState {
  token: string | null;
  session: Session | null;
  reason: "expired" | "signed-out" | "unauthorized" | null;   // why the last session ended
  setToken: (token: string | null, reason?: AuthState["reason"]) => void;
}

function readToken(): string | null {
  try {
    const t = localStorage.getItem(TOKEN_KEY);
    return decodeSession(t) ? t : null;
  } catch {
    return null;
  }
}

const initial = readToken();

export const useAuthStore = create<AuthState>((set) => ({
  token: initial,
  session: decodeSession(initial),
  reason: null,
  setToken: (token, reason = null) => {
    try {
      if (token) localStorage.setItem(TOKEN_KEY, token);
      else localStorage.removeItem(TOKEN_KEY);
    } catch {
      /* private mode: keep the session in memory only */
    }
    set({ token, session: decodeSession(token), reason: token ? null : reason });
  },
}));

// Other tabs signing in or out
if (typeof window !== "undefined") {
  window.addEventListener("storage", (e) => {
    if (e.key === TOKEN_KEY) {
      const t = readToken();
      useAuthStore.setState({ token: t, session: decodeSession(t) });
    }
  });
}

// Sign out exactly when the token expires
let expiryTimer: ReturnType<typeof setTimeout> | undefined;
useAuthStore.subscribe((s) => {
  clearTimeout(expiryTimer);
  const exp = s.session?.expiresAt;
  if (exp) {
    expiryTimer = setTimeout(() => useAuthStore.getState().setToken(null, "expired"), Math.max(0, exp - Date.now()));
  }
});
