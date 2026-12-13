import axios, { type AxiosError, type AxiosInstance } from "axios";
import { ATTACK_API_URL, API_URL, ApiError } from "@/lib/api";
import { CASE_API_URL } from "@/lib/cases";
import { MODEL_API_URL } from "@/lib/modelHealth";
import { useAuthStore } from "@/store/auth";

// One axios client per backend service. Interceptors attach the bearer token, sign out on 401 and turn
// every failure into ApiError(status, readable message) so screens can show it as-is.

function detailOf(e: AxiosError): string {
  const body = e.response?.data as { detail?: unknown } | undefined;
  if (typeof body?.detail === "string") return body.detail;
  if (Array.isArray(body?.detail)) return body.detail.map((d: { msg?: string }) => d.msg ?? "invalid").join("; ");
  if (e.code === "ECONNABORTED") return "The request timed out";
  if (!e.response) return "The service is unreachable";
  return e.response.statusText || `HTTP ${e.response.status}`;
}

export function makeClient(baseURL: string, timeout = 10_000): AxiosInstance {
  const c = axios.create({ baseURL, timeout });
  c.interceptors.request.use((cfg) => {
    const token = useAuthStore.getState().token;
    if (token) cfg.headers.set("Authorization", `Bearer ${token}`);
    return cfg;
  });
  c.interceptors.response.use(
    (r) => r,
    (e: AxiosError) => {
      if (axios.isCancel(e)) return Promise.reject(e);
      const status = e.response?.status ?? 0;
      if (status === 401) useAuthStore.getState().setToken(null, "unauthorized");
      return Promise.reject(new ApiError(status, detailOf(e)));
    },
  );
  return c;
}

export const gateway = makeClient(API_URL);
export const caseApi = makeClient(CASE_API_URL);
export const scoringApi = makeClient(MODEL_API_URL);
export const attackApi = makeClient(ATTACK_API_URL, 30_000);

/** Retry only transient failures (network, 5xx, 429), never auth or validation errors. */
export function shouldRetry(failureCount: number, error: unknown): boolean {
  if (failureCount >= 2) return false;
  const status = error instanceof ApiError ? error.status : 0;
  return status === 0 || status === 429 || status >= 500;
}
