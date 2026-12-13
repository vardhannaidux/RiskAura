// Model-health data for the Models page: GET /v1/models/health (scoring service, viewer role).
// Mirrors ml/model_health.py build_payload(). Falls back to a bundled sample when the API is unreachable.
import { apiFetch } from "@/lib/api";
import sample from "@/lib/model-health.sample.json";
import { backendUrl } from "@/lib/config";

export const MODEL_API_URL =
  backendUrl("/api/scoring") ?? (import.meta.env.VITE_MODEL_API_URL as string | undefined) ?? "http://localhost:8002";

export interface PrCurve {
  precision: number[];
  recall: number[];
  threshold: number[];
}

export interface Confusion {
  threshold: number;
  tp: number;
  fp: number;
  fn: number;
  tn: number;
  precision: number | null;
  recall: number | null;
}

export interface CalibrationBin {
  bin: number;
  predicted: number;
  observed: number;
  count: number;
}

export interface PsiFeature {
  name: string;
  psi: number | null;
  ks: number | null;
  breach: boolean;
}

export interface PsiBlock {
  features: PsiFeature[];
  max_feature_psi: number | null;
  drifted: boolean;
  breaches: string[];
  generated_at: number | string | null;
}

export interface ModelRow {
  role: "champion" | "challenger";
  model: string;
  valid_pr_auc: number | null;
  test_pr_auc: number | null;
  "recall_at_0.5pct": number | null;
  "recall_at_1pct": number | null;
}

export interface ModelHealth {
  available: boolean;
  drift_available: boolean;
  combined: {
    pr_auc: number | null;
    thresholds: { review: number; decline: number; cost: number } | null;
    test: Record<string, number> | null;
  } | null;
  layers: Record<string, { pr_auc: number | null }>;
  pr_curve: PrCurve | null;
  confusion_matrix: Confusion | null;
  calibration_curve: CalibrationBin[] | null;
  psi: PsiBlock | null;
  champion_challenger: { champion: ModelRow | null; challenger: ModelRow | null } | null;
  sample?: boolean;
  note?: string;
}

export const SAMPLE_MODEL_HEALTH = sample as unknown as ModelHealth;

export type HealthSource = "live" | "sample";
export interface HealthState {
  data: ModelHealth;
  source: HealthSource;
  error: string | null;
}

export function fetchModelHealth(): Promise<ModelHealth> {
  return apiFetch<ModelHealth>(MODEL_API_URL, "/v1/models/health");
}

/** Live data when the API answers; otherwise the bundled sample, with the reason. Never throws. */
export async function loadModelHealth(fetcher: () => Promise<ModelHealth> = fetchModelHealth): Promise<HealthState> {
  try {
    return { data: await fetcher(), source: "live", error: null };
  } catch (e) {
    return { data: SAMPLE_MODEL_HEALTH, source: "sample", error: e instanceof Error ? e.message : String(e) };
  }
}

/** PSI above 0.2 is the usual "significant shift" line (matches ml/drift.py). */
export const PSI_BREACH = 0.2;
