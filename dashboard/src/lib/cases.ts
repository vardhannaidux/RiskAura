import { apiFetch } from "@/lib/api";
import type { CaseRow, CaseStatus } from "@/lib/types";
import { backendUrl } from "@/lib/config";

export const CASE_API_URL =
  backendUrl("/api/case") ?? (import.meta.env.VITE_CASE_API_URL as string | undefined) ?? "http://localhost:8003";

export function listCases(status: CaseStatus | null = "OPEN", limit = 50): Promise<CaseRow[]> {
  const q = new URLSearchParams({ limit: String(limit) });
  if (status) q.set("status", status);
  return apiFetch<CaseRow[]>(CASE_API_URL, `/v1/cases?${q}`);
}

export function assignCase(caseId: string): Promise<CaseRow> {
  return apiFetch<CaseRow>(CASE_API_URL, `/v1/cases/${encodeURIComponent(caseId)}/assign`, { method: "POST" });
}

export function labelCase(caseId: string, isFraud: boolean, fraudType?: string, notes?: string): Promise<CaseRow> {
  return apiFetch<CaseRow>(CASE_API_URL, `/v1/cases/${encodeURIComponent(caseId)}/label`, {
    method: "POST",
    body: JSON.stringify({ is_fraud: isFraud, fraud_type: fraudType ?? null, notes: notes ?? null }),
  });
}
