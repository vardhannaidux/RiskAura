// Mirrors schemas/avro/decision.avsc, alert.avsc and the case service's Case dataclass.
export type Decision = "APPROVE" | "REVIEW" | "DECLINE";

export interface DecisionEvent {
  txn_id: string;
  payer_id: string;
  decided_at: number;
  decision: Decision;
  risk_score: number;
  layer_scores: Record<string, number>;
  reason_codes: string[];
  rules_fired?: string[];
  model_version: string;
  challenger_score?: number | null;
  degraded?: boolean;
  latency_ms: number;
}

export interface AlertEvent {
  alert_id: string;
  created_at: number;
  kind: "TXN_DECLINED" | "TXN_REVIEW" | "MULE_RING" | "DRIFT" | "SYSTEM";
  severity: "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
  subject_ids: string[];
  summary: string;
  reason_codes?: string[];
}

export type CaseStatus = "OPEN" | "IN_REVIEW" | "CONFIRMED_FRAUD" | "FALSE_POSITIVE";

export interface CaseRow {
  case_id: string;
  txn_id: string;
  payer_id: string;
  risk_score: number;
  decision: string;
  reason_codes: string[];
  priority: number;
  status: CaseStatus;
  assigned_to: string | null;
  created_at: number;
  resolved_at: number | null;
  notes: string | null;
}
