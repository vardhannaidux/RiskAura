// Placeholder data until the realtime/case services are wired in (T15, T14).
export type Decision = "APPROVE" | "REVIEW" | "DECLINE";

export interface TxnRow {
  txn_id: string;
  payer_id: string;
  amount: number;
  city: string;
  lat: number;
  lon: number;
  decision: Decision;
  risk_score: number;
  reason: string;
}

export const TXNS: TxnRow[] = [
  { txn_id: "T1001", payer_id: "U0001241", amount: 450, city: "Mumbai", lat: 19.076, lon: 72.878, decision: "APPROVE", risk_score: 0.02, reason: "" },
  { txn_id: "T1002", payer_id: "U0000613", amount: 74500, city: "Delhi", lat: 28.614, lon: 77.209, decision: "DECLINE", risk_score: 0.93, reason: "Large amount to a first-time payee" },
  { txn_id: "T1003", payer_id: "U0001064", amount: 9800, city: "Pune", lat: 18.52, lon: 73.857, decision: "REVIEW", risk_score: 0.41, reason: "9 payments in the last 1 minute" },
  { txn_id: "T1004", payer_id: "U0000701", amount: 1200, city: "Kolkata", lat: 22.573, lon: 88.364, decision: "REVIEW", risk_score: 0.35, reason: "Payment from a new device" },
];

export const CASES = [
  { case_id: "C-T1003", txn_id: "T1003", priority: 0.88, status: "OPEN", risk_score: 0.41 },
  { case_id: "C-T1004", txn_id: "T1004", priority: 0.80, status: "OPEN", risk_score: 0.35 },
];

export const RINGS = [
  { ring_id: 7, accounts: 14, flow_through: 0.96, total_inr: 1_250_000 },
  { ring_id: 12, accounts: 9, flow_through: 0.91, total_inr: 480_000 },
];

export const MODELS = [
  { name: "lightgbm", version: "v3", pr_auc: 0.0, role: "champion" },
  { name: "lightgbm", version: "v4", pr_auc: 0.0, role: "challenger (shadow)" },
];
