// Plain-language definitions of the simulator's 12 scenarios (simulator/scenarios.py). Definitions only;
// the list itself always comes from GET /v1/attacks.
export const SCENARIO_INFO: Record<string, { title: string; what: string; signal: string }> = {
  upi_pin_testing: { title: "UPI PIN testing", what: "Repeated payment attempts with wrong PINs to find a working one.", signal: "pin_attempts, velocity" },
  account_takeover: { title: "Account takeover", what: "A stolen account is used from a new device to drain funds.", signal: "new device, large amount" },
  sim_swap_takeover: { title: "SIM-swap takeover", what: "The victim's SIM is swapped, then large payments go out.", signal: "sim_changed_recently + amount" },
  impossible_travel: { title: "Impossible travel", what: "A genuine payment at home, then one from a city 1,000+ km away minutes later.", signal: "travel speed" },
  collect_request_scam: { title: "Collect-request scam", what: "The victim approves a fraudulent collect (pull) request.", signal: "collect type, first-time payee" },
  fake_qr_merchant: { title: "Fake QR merchant", what: "Payments to a freshly created merchant through tampered QR codes.", signal: "new payee, QR channel" },
  mule_ring_layering: { title: "Mule-ring layering", what: "Stolen money hops through layers of mule accounts within minutes.", signal: "graph: fan-in, pass-through" },
  synthetic_identity: { title: "Synthetic identity", what: "New fake accounts build trust with small transfers, then bust out together.", signal: "account age, burst" },
  refund_abuse: { title: "Refund abuse", what: "Abnormal refund patterns used to pull money out.", signal: "refund volume" },
  velocity_burst: { title: "Velocity burst", what: "Many payments from one account in a few minutes.", signal: "payments per minute" },
  dormant_account_revival: { title: "Dormant account revival", what: "A long-inactive account suddenly sends large amounts.", signal: "time since last, amount vs usual" },
  cash_out_fan_out: { title: "Cash-out fan-out", what: "One account pays out to many accounts at once.", signal: "fan-out, graph" },
};

export function scenarioTitle(s: string): string {
  return SCENARIO_INFO[s]?.title ?? s.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}
