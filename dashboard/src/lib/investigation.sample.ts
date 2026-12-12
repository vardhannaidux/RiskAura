// Offline sample: a small mule ring (A fans money out to B and C, C/D/E share a device, E cashes out to F).
// Used only when the case service is unreachable; the page labels it as sample data.
import type { Investigation } from "@/lib/investigation";

const HOUR = 3_600_000;
const T0 = Date.UTC(2026, 11, 10, 9, 0);

export const SAMPLE_INVESTIGATION: Investigation & { sample: true } = {
  account_id: "U-SAMPLE-A",
  role: "analyst",
  masked: false,
  sample: true,
  timeline: [
    { txn_id: "S-106", at: T0 + 6 * HOUR, direction: "out", counterparty: "U-SAMPLE-F", amount: 49000, txn_type: "P2P", channel: "app", device_id: "dev-9f2", decision: "DECLINE", risk_score: 0.91 },
    { txn_id: "S-104", at: T0 + 3 * HOUR, direction: "out", counterparty: "U-SAMPLE-C", amount: 19500, txn_type: "P2P", channel: "app", device_id: "dev-1a7", decision: "REVIEW", risk_score: 0.58 },
    { txn_id: "S-101", at: T0 + HOUR, direction: "in", counterparty: "U-SAMPLE-X", amount: 900, txn_type: "P2P", channel: "web", device_id: "dev-4c0", decision: "APPROVE", risk_score: 0.04 },
  ],
  devices: [
    { device_id: "dev-1a7", accounts_seen: 3, other_accounts: ["U-SAMPLE-C", "U-SAMPLE-D"] },
  ],
  linked_accounts: {
    max_hops: 2,
    nodes: [
      { account_id: "U-SAMPLE-A", hops: 0 },
      { account_id: "U-SAMPLE-B", hops: 1 },
      { account_id: "U-SAMPLE-C", hops: 1 },
      { account_id: "U-SAMPLE-D", hops: 2 },
      { account_id: "U-SAMPLE-E", hops: 2 },
      { account_id: "U-SAMPLE-F", hops: 1 },
    ],
    edges: [
      { source: "U-SAMPLE-A", target: "U-SAMPLE-B", kind: "money", count: 2, amount: 31000 },
      { source: "U-SAMPLE-A", target: "U-SAMPLE-C", kind: "money", count: 1, amount: 19500 },
      { source: "U-SAMPLE-A", target: "U-SAMPLE-F", kind: "money", count: 1, amount: 49000 },
      { source: "U-SAMPLE-C", target: "U-SAMPLE-D", kind: "shared_device", count: 1, devices: ["dev-1a7"] },
      { source: "U-SAMPLE-C", target: "U-SAMPLE-E", kind: "shared_device", count: 1, devices: ["dev-1a7"] },
      { source: "U-SAMPLE-D", target: "U-SAMPLE-E", kind: "money", count: 3, amount: 61000 },
      { source: "U-SAMPLE-E", target: "U-SAMPLE-F", kind: "money", count: 2, amount: 58000 },
    ],
  },
  reason_codes: {
    txn_id: "S-106", decided_at: T0 + 6 * HOUR, decision: "DECLINE", risk_score: 0.91,
    codes: ["amount 12x the usual", "payee linked to a flagged device", "new payee"],
    layer_scores: { rules: 0.7, gbm_xgboost: 0.94, isolation_forest: 0.62, graph: 0.88 },
  },
  truncated: false,
};
