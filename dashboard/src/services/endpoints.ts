// Typed calls to the real backend. Shapes follow the services' responses exactly (services/*/main.py);
// nothing here is invented. Every call accepts an AbortSignal so TanStack Query can cancel it.
import { attackApi, caseApi, gateway, scoringApi } from "@/services/http";
import type { Decision } from "@/lib/types";

type Sig = { signal?: AbortSignal };

// ---------- transactions (case service, T59) ----------
export interface TxnRow {
  txn_id: string;
  payer_id: string;
  payee_id: string;
  payer_vpa: string | null;
  payee_vpa: string | null;
  amount: number;
  event_time: number;
  risk_score: number | null;
  decision: Decision | null;
  reason_codes: string[];
  latency_ms: number | null;
  model_version: string | null;
  city: string | null;
  lat: number | null;
  lon: number | null;
  channel: string | null;
  txn_type: string | null;
  degraded: boolean | null;
}
export interface TxnDetail extends TxnRow {
  layer_scores?: Record<string, number>;
  rules_fired?: string[];
}
export interface TxnPage {
  items: TxnRow[];
  total: number;
  page: number;
  page_size: number;
}
export interface TxnQuery {
  page: number;
  page_size: number;
  sort?: "event_time" | "amount" | "risk_score";
  order?: "asc" | "desc";
  decision?: Decision;
  min_score?: number;
  max_score?: number;
  payer_id?: string;
  payee_id?: string;
  q?: string;
  since?: number;
  until?: number;
}
export const listTransactions = (q: TxnQuery, { signal }: Sig = {}) =>
  caseApi.get<TxnPage>("/v1/transactions", { params: q, signal }).then((r) => r.data);
export const getTransaction = (id: string, { signal }: Sig = {}) =>
  caseApi.get<TxnDetail>(`/v1/transactions/${encodeURIComponent(id)}`, { signal }).then((r) => r.data);

// ---------- geo + rings (case service, T60) ----------
export interface GeoFeature {
  type: "Feature";
  geometry: { type: "Point"; coordinates: [number, number] };
  properties: { txn_id: string; decision: Decision | null; risk_score: number | null; amount: number; city: string | null };
}
export interface GeoCollection {
  type: "FeatureCollection";
  features: GeoFeature[];
}
export const geoTransactions = (p: { since?: number; decision?: Decision; limit?: number }, { signal }: Sig = {}) =>
  caseApi.get<GeoCollection>("/v1/geo/transactions", { params: p, signal }).then((r) => r.data);

export interface TravelPoint {
  txn_id: string;
  city: string | null;
  lat: number;
  lon: number;
  event_time?: number;
}
export interface ImpossibleTravel {
  payer_id: string;
  from: TravelPoint;
  to: TravelPoint;
  km: number;
  kmh: number;
}
export const impossibleTravel = (limit = 50, { signal }: Sig = {}) =>
  caseApi.get<ImpossibleTravel[] | { items: ImpossibleTravel[] }>("/v1/geo/impossible-travel", { params: { limit }, signal })
    .then((r) => (Array.isArray(r.data) ? r.data : r.data.items ?? []));

export interface RingEdge {
  source: string;
  target: string;
  kind: "money" | "shared_device";
  amount: number;
  count: number;
}
export interface Ring {
  id: string;
  size: number;
  members: string[];
  edges: RingEdge[];
  total_inr: number;
  flagged_share: number;
  central: { account_id: string; degree: number; pagerank: number }[];
}
export interface RingsResponse {
  rings: Ring[];
  count: number;
  flagged_transactions: number;
}
export const muleRings = (p: { min_size?: number; limit?: number } = {}, { signal }: Sig = {}) =>
  caseApi.get<RingsResponse>("/v1/graph/rings", { params: p, signal }).then((r) => r.data);

// ---------- cases + audit (case service) ----------
export interface AuditEntry {
  actor: string;
  action: string;
  entity_type: string;
  entity_id: string;
  details: Record<string, unknown>;
  at?: number | string;
  created_at?: number | string;
}
export const auditTrail = (entityId: string, limit = 100, { signal }: Sig = {}) =>
  caseApi.get<AuditEntry[]>("/v1/audit", { params: { entity_id: entityId, limit }, signal }).then((r) => r.data);

// ---------- system (gateway, T61) ----------
export type HealthStatus = "ok" | "degraded" | "down" | "unknown";
export interface ComponentHealth {
  name: string;
  status: HealthStatus;
  latency_ms: number | null;
  error: string | null;
}
export interface SystemHealth {
  status: "ok" | "degraded" | "down";
  checked_at: number;
  services: ComponentHealth[];
  dependencies: ComponentHealth[];
  consumer_lag: { group: string; lag: number; partitions: number }[];
}
export const systemHealth = ({ signal }: Sig = {}) =>
  gateway.get<SystemHealth>("/v1/system/health", { signal }).then((r) => r.data);

export type SystemMetrics =
  | { available: false; reason: string }
  | { available: true; queries: Record<string, string>; values: Record<string, number | null> };
export const systemMetrics = ({ signal }: Sig = {}) =>
  gateway.get<SystemMetrics>("/v1/system/metrics", { signal }).then((r) => r.data);

// ---------- models (scoring, T62) ----------
export interface RegistryVersion {
  version: string;
  stage?: string;
  current_stage?: string;
  aliases?: string[];
  run_id?: string;
  metrics?: Record<string, number>;
  created_at?: number | string;
  creation_timestamp?: number;
  status?: string;
}
export interface LocalArtifact {
  available: boolean;
  reason?: string;
  chosen_gbm?: string;
  candidates?: Record<string, Record<string, Record<string, number>>>;   // model -> split -> metric
  data?: Record<string, number>;
  exported_at?: number;
}
export interface Registry {
  available: boolean;
  reason?: string;
  model_name: string;
  versions: RegistryVersion[];
  local: LocalArtifact;
}
export const modelRegistry = ({ signal }: Sig = {}) =>
  scoringApi.get<Registry>("/v1/models/registry", { signal }).then((r) => r.data);

// ---------- attacks (simulator API) ----------
export const attackScenarios = ({ signal }: Sig = {}) =>
  attackApi.get<string[]>("/v1/attacks", { signal }).then((r) => r.data);
