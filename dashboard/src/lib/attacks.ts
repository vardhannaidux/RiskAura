import { apiFetch, ATTACK_API_URL } from "@/lib/api";

// Mirrors simulator/scenarios.py; used when the attack API cannot be reached.
export const KNOWN_SCENARIOS = [
  "account_takeover",
  "cash_out_fan_out",
  "collect_request_scam",
  "dormant_account_revival",
  "fake_qr_merchant",
  "impossible_travel",
  "mule_ring_layering",
  "refund_abuse",
  "sim_swap_takeover",
  "synthetic_identity",
  "upi_pin_testing",
  "velocity_burst",
] as const;

export const MAX_COUNT = 20;

export interface AttackResult {
  scenario: string;
  incidents: number;
  transactions: number;
  txn_ids: string[];
  launched_by: string;
}

export function listAttacks(): Promise<string[]> {
  return apiFetch<string[]>(ATTACK_API_URL, "/v1/attacks");
}

export function launchAttack(scenario: string, count = 1): Promise<AttackResult> {
  const n = Math.min(MAX_COUNT, Math.max(1, Math.floor(count)));
  return apiFetch<AttackResult>(
    ATTACK_API_URL,
    `/v1/attacks/${encodeURIComponent(scenario)}?count=${n}`,
    { method: "POST" },
  );
}

export function label(scenario: string): string {
  return scenario.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}
