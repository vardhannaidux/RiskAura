// Account investigation data: GET /v1/accounts/{id} on the case service (T49, viewer role).
// Shape mirrors services/case/investigation.py build_investigation().
import { apiFetch } from "@/lib/api";
import { CASE_API_URL } from "@/lib/cases";
import { SAMPLE_INVESTIGATION } from "@/lib/investigation.sample";
import type { Decision } from "@/lib/types";

export interface TimelineItem {
  txn_id: string;
  at: number;
  direction: "in" | "out";
  counterparty: string;
  amount: number;
  channel?: string | null;
  txn_type?: string | null;
  device_id?: string | null;
  decision?: Decision;
  risk_score?: number;
}

export interface DeviceItem {
  device_id: string;
  accounts_seen: number;
  other_accounts: string[];
}

export interface GraphNode {
  account_id: string;
  hops: number;
}

export interface GraphEdge {
  source: string;
  target: string;
  kind: "money" | "shared_device";
  count: number;
  amount?: number;
  devices?: string[];
}

export interface ReasonBlock {
  txn_id: string;
  decided_at: number;
  decision: Decision;
  risk_score: number;
  codes: string[];
  layer_scores: Record<string, number>;
}

export interface Investigation {
  account_id: string;
  role: string;
  masked: boolean;
  timeline: TimelineItem[];
  devices: DeviceItem[];
  linked_accounts: { max_hops: number; nodes: GraphNode[]; edges: GraphEdge[] };
  reason_codes: ReasonBlock | null;
  truncated: boolean;
  sample?: boolean;
}

export function fetchInvestigation(accountId: string, timelineLimit = 100): Promise<Investigation> {
  return apiFetch<Investigation>(
    CASE_API_URL,
    `/v1/accounts/${encodeURIComponent(accountId)}?timeline_limit=${timelineLimit}`,
  );
}

export type InvestigationSource = "live" | "sample";

/** Live data when the API answers, otherwise the bundled sample ring. Never throws. */
export async function loadInvestigation(
  accountId: string,
  fetcher: (id: string) => Promise<Investigation> = fetchInvestigation,
): Promise<{ data: Investigation; source: InvestigationSource; error: string | null }> {
  try {
    return { data: await fetcher(accountId), source: "live", error: null };
  } catch (e) {
    return { data: SAMPLE_INVESTIGATION, source: "sample", error: e instanceof Error ? e.message : String(e) };
  }
}
