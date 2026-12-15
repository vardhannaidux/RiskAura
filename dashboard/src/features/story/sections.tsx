import { ChevronDown, Clock, Eye, FileSearch, Network, ShieldAlert, UserCog, Users } from "lucide-react";
import { Link } from "react-router-dom";
import { TiltCard } from "@/components/aura/TiltCard";
import { SCENARIO_INFO } from "@/features/attacks/scenarios";

function Eyebrow({ children }: { children: string }) {
  return <p className="text-2xs font-semibold uppercase tracking-[0.2em] text-secondary">{children}</p>;
}

/* ---------- Why it exists ---------- */
const WHY = [
  { icon: Clock, title: "Money moves in seconds", text: "A UPI payment settles almost instantly, so a fraud check has to finish before the money leaves, not in a nightly batch. Risk Aura decides inline, in milliseconds." },
  { icon: Network, title: "Fraud travels in networks", text: "Stolen money is pushed through chains of mule accounts. Looking at one payment at a time misses it; looking at who pays whom, and which accounts share devices, does not." },
  { icon: FileSearch, title: "Every flag needs a reason", text: "Analysts must act quickly and customers deserve an answer. Each decision carries reason codes and per-layer scores, so nothing is a black box." },
];

export function WhySection() {
  return (
    <section id="why" data-why className="scroll-mt-20 space-y-8">
      <div className="max-w-2xl">
        <Eyebrow>Why it exists</Eyebrow>
        <h2 className="mt-3 text-3xl font-bold tracking-tight md:text-4xl">Instant payments need instant, explainable defence</h2>
        <p className="mt-4 text-muted-foreground md:text-lg">
          Risk Aura is a working model of a bank-grade fraud platform for UPI: it watches the live stream of payments,
          scores each one, explains why, and links suspicious accounts into the rings that move stolen money.
        </p>
      </div>
      <div className="grid gap-4 md:grid-cols-3">
        {WHY.map(({ icon: Icon, title, text }) => (
          <TiltCard key={title} className="p-6" >
            <div data-why-item>
              <Icon className="h-6 w-6 text-secondary" aria-hidden />
              <h3 className="mt-4 text-lg font-semibold">{title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{text}</p>
            </div>
          </TiltCard>
        ))}
      </div>
    </section>
  );
}

/* ---------- Anatomy of a decision (worked example using the real combiner weights and thresholds) ---------- */
const LAYERS = [
  { key: "Rules", weight: 0.15, score: 0.9, note: "first-time payee above the ₹50,000 cap" },
  { key: "Gradient boosting", weight: 0.55, score: 0.86, note: "learned fraud patterns" },
  { key: "Anomaly", weight: 0.1, score: 0.72, note: "unlike anything this payer has done" },
  { key: "Graph", weight: 0.2, score: 0.64, note: "payee two hops from a known mule ring" },
];
const COMBINED = LAYERS.reduce((s, l) => s + l.weight * l.score, 0) / LAYERS.reduce((s, l) => s + l.weight, 0);
const REASONS = ["RULE_AMOUNT_CAP_NEW_PAYEE", "Amount far above this payer's usual", "First payment from a new device", "Payee linked to a flagged ring"];

export function DecisionSection() {
  return (
    <section id="decision" data-decision className="scroll-mt-20 space-y-8">
      <div className="mx-auto max-w-2xl text-center">
        <Eyebrow>Anatomy of a decision</Eyebrow>
        <h2 className="mt-3 text-3xl font-bold tracking-tight md:text-4xl">One payment, scored step by step</h2>
        <p className="mt-4 text-muted-foreground">An example of what happens to a single risky payment. The weights and thresholds are the ones the scoring service really uses.</p>
      </div>
      <div className="grid gap-5 lg:grid-cols-[0.9fr_1.4fr_0.9fr]">
        {/* the payment */}
        <div className="aura-border rounded-2xl bg-card/45 p-5 backdrop-blur-xl">
          <p className="text-xs font-medium text-muted-foreground">1 · The payment arrives</p>
          <p className="mt-3 text-3xl font-bold tabular">₹62,000</p>
          <dl className="mt-4 space-y-2 text-sm">
            {[["From", "U0004115 (usual: ₹3,400)"], ["To", "M000372 · first time"], ["When", "02:14 IST"], ["Device", "never seen before"], ["Channel", "UPI collect"]].map(([k, v]) => (
              <div key={k} className="flex justify-between gap-3 border-b border-border/50 pb-1.5"><dt className="text-muted-foreground">{k}</dt><dd className="text-right font-medium">{v}</dd></div>
            ))}
          </dl>
        </div>
        {/* the layers */}
        <div className="aura-border rounded-2xl bg-card/45 p-5 backdrop-blur-xl">
          <p className="text-xs font-medium text-muted-foreground">2 · Each layer scores it (0 to 1), then a weighted mean</p>
          <ul className="mt-4 space-y-4">
            {LAYERS.map((l) => (
              <li key={l.key}>
                <div className="flex items-baseline justify-between text-sm">
                  <span className="font-medium">{l.key} <span className="text-xs font-normal text-muted-foreground">weight {l.weight.toFixed(2)}</span></span>
                  <span className="tabular font-semibold">{l.score.toFixed(2)}</span>
                </div>
                <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-muted/60">
                  <div data-bar className="h-full origin-left rounded-full bg-gradient-to-r from-primary via-secondary to-danger" style={{ width: `${l.score * 100}%` }} />
                </div>
                <p className="mt-1 text-xs text-muted-foreground">{l.note}</p>
              </li>
            ))}
          </ul>
          <div className="mt-5 rounded-xl bg-background/40 p-3 text-sm">
            <div className="flex justify-between"><span className="text-muted-foreground">Combined risk score</span><span className="text-aurora text-lg font-bold tabular">{COMBINED.toFixed(2)}</span></div>
            <div className="relative mt-3 h-3 rounded-full bg-[linear-gradient(to_right,hsl(var(--ok))_0%,hsl(var(--ok))_30%,hsl(var(--warn))_30%,hsl(var(--warn))_80%,hsl(var(--danger))_80%)] opacity-80">
              <span aria-hidden className="absolute -top-1 h-5 w-1.5 -translate-x-1/2 rounded-full bg-foreground shadow-[0_0_12px_hsl(var(--foreground))]" style={{ left: `${COMBINED * 100}%` }} />
            </div>
            <div className="mt-1.5 flex justify-between text-2xs text-muted-foreground"><span>0 approve</span><span>0.30 review</span><span>0.80 decline</span><span>1</span></div>
          </div>
        </div>
        {/* the outcome */}
        <div className="aura-border flex flex-col rounded-2xl bg-card/45 p-5 backdrop-blur-xl">
          <p className="text-xs font-medium text-muted-foreground">3 · Decision and reasons</p>
          <span className="mt-3 inline-flex w-fit items-center gap-2 rounded-full bg-danger/15 px-3 py-1 text-sm font-semibold text-danger"><ShieldAlert className="h-4 w-4" aria-hidden />DECLINE</span>
          <ol className="mt-4 list-decimal space-y-1.5 pl-5 text-sm">
            {REASONS.map((r) => <li key={r}>{r}</li>)}
          </ol>
          <p className="mt-auto pt-4 text-xs text-muted-foreground">The alert reaches the control room in well under a second, and the payee's ring is one click away in Graph intelligence.</p>
        </div>
      </div>
      <ul className="grid gap-3 text-sm md:grid-cols-3">
        {[
          ["Below 0.30", "Approved. The payment goes through untouched.", "text-ok"],
          ["0.30 to 0.80", "Sent to review. A case opens for an analyst, ranked by risk and amount.", "text-warn"],
          ["0.80 and above", "Declined. A blocklist hit declines outright, whatever the score.", "text-danger"],
        ].map(([band, text, tone]) => (
          <li key={band} className="rounded-xl border border-border/60 bg-surface/40 p-4 backdrop-blur"><span className={`font-semibold ${tone}`}>{band}</span><p className="mt-1 text-muted-foreground">{text}</p></li>
        ))}
      </ul>
      <p className="text-center text-xs text-muted-foreground">If a layer is unavailable it is left out and the remaining weights are rescaled, so scoring never stops; the decision is marked as degraded.</p>
    </section>
  );
}

/* ---------- Fraud patterns ---------- */
export function PatternsSection() {
  return (
    <section id="patterns" data-patterns className="scroll-mt-20 space-y-8">
      <div className="max-w-2xl">
        <Eyebrow>What it catches</Eyebrow>
        <h2 className="mt-3 text-3xl font-bold tracking-tight md:text-4xl">Twelve real-world UPI fraud patterns</h2>
        <p className="mt-4 text-muted-foreground">Each one can be replayed from the Attack simulator. The chips show the signals that give it away.</p>
      </div>
      <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {Object.entries(SCENARIO_INFO).map(([id, s], i) => (
          <li key={id} data-pattern className="group aura-border relative overflow-hidden rounded-2xl bg-card/40 p-5 backdrop-blur-xl transition-transform duration-300 hover:-translate-y-1">
            <span aria-hidden className="absolute -right-3 -top-5 text-7xl font-black text-foreground/[0.04] transition-colors group-hover:text-primary/10">{String(i + 1).padStart(2, "0")}</span>
            <h3 className="font-semibold">{s.title}</h3>
            <p className="mt-1.5 text-sm text-muted-foreground">{s.what}</p>
            <div className="mt-3 flex flex-wrap gap-1.5">
              {s.signal.split(/,|\+/).map((t) => t.trim()).filter(Boolean).map((t) => (
                <span key={t} className="rounded-full bg-secondary/10 px-2 py-0.5 text-2xs font-medium text-secondary">{t}</span>
              ))}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

/* ---------- Roles + console tour ---------- */
const ROLES = [
  { icon: Eye, role: "Viewer", text: "Read-only: live decisions, transactions, cases, graphs, models and system health. Cannot label cases or launch attacks." },
  { icon: Users, role: "Analyst", text: "Everything a viewer sees, plus labelling cases as fraud or genuine and launching attack scenarios." },
  { icon: UserCog, role: "Admin", text: "Everything an analyst can do, plus the audit trail that records who changed what on every case." },
];
const TOUR = [
  ["/", "Control room", "Live decisions, KPIs, alerts and the risk mix, as they happen."],
  ["/transactions", "Transactions", "Every scored payment, filterable, with the full explanation one click away."],
  ["/cases", "Cases", "The review queue, priority-ranked, with evidence and labelling."],
  ["/investigate", "Investigate", "One account in depth: history, devices, counterparties, map."],
  ["/graph", "Graph intelligence", "Detected mule rings and the money flowing through them."],
  ["/models", "Models & MLOps", "Precision, recall, calibration, drift and the model registry."],
  ["/attacks", "Attack simulator", "Inject labelled fraud and watch it get caught."],
  ["/system", "System health", "Every service, Kafka lag and the live connection."],
];

export function RolesAndTour({ showTour = true }: { showTour?: boolean }) {
  return (
    <section className={showTour ? "grid gap-10 lg:grid-cols-2" : "mx-auto max-w-3xl"}>
      <div data-roles className="space-y-5">
        <Eyebrow>Who uses it</Eyebrow>
        <h2 className="text-3xl font-bold tracking-tight">Three roles, least privilege</h2>
        <ul className="space-y-3">
          {ROLES.map(({ icon: Icon, role, text }) => (
            <li key={role} data-role className="flex gap-4 rounded-2xl border border-border/60 bg-surface/40 p-4 backdrop-blur">
              <span className="bg-aurora grid h-10 w-10 shrink-0 place-items-center rounded-xl text-background"><Icon className="h-5 w-5" aria-hidden /></span>
              <div><h3 className="font-semibold">{role}</h3><p className="mt-0.5 text-sm text-muted-foreground">{text}</p></div>
            </li>
          ))}
        </ul>
      </div>
      {showTour && <div data-tour className="space-y-5">
        <Eyebrow>A tour of the console</Eyebrow>
        <h2 className="text-3xl font-bold tracking-tight">Where to find what</h2>
        <ul className="divide-y divide-border/60 rounded-2xl border border-border/60 bg-surface/40 backdrop-blur">
          {TOUR.map(([to, name, text]) => (
            <li key={to} data-tour-item>
              <Link to={to} className="group flex items-center gap-4 px-4 py-3 transition-colors hover:bg-primary/10">
                <span className="w-36 shrink-0 text-sm font-semibold group-hover:text-primary">{name}</span>
                <span className="text-sm text-muted-foreground">{text}</span>
              </Link>
            </li>
          ))}
        </ul>
      </div>}
    </section>
  );
}

/* ---------- FAQ ---------- */
const FAQ = [
  ["Is this real customer data?", "No. Every account and payment is generated by the built-in simulator, which models ordinary spending habits plus the twelve fraud patterns. No real person's data is used."],
  ["How fast is a decision?", "Scoring targets under 150 ms at the 99th percentile, and decisions reach this dashboard over a websocket usually within a second of the payment arriving."],
  ["What happens if part of the system fails?", "Each service fails independently. If a model is down, rules and the remaining layers keep scoring; if Kafka or Redis hiccups, the gateway answers 503 with Retry-After instead of losing payments. Chaos tests check this."],
  ["How are the models trained and kept honest?", "Gradient boosting and an isolation forest are trained on labelled simulator history, evaluated on a held-out week, calibrated, and monitored for drift with PSI. Analyst labels from the case queue feed the next training run."],
  ["How does it find mule rings?", "Payments become a directed money graph, joined with shared-device links. Label propagation groups tightly connected accounts into communities, which are ranked by money moved; PageRank picks out the central accounts."],
  ["Can I try it myself?", "Yes. Open the Attack simulator, launch any scenario and switch to the Control room to watch the injected payments get scored and flagged."],
];

export function FaqSection() {
  return (
    <section id="faq" data-faq className="mx-auto max-w-3xl scroll-mt-20 space-y-6">
      <div className="text-center">
        <Eyebrow>Questions</Eyebrow>
        <h2 className="mt-3 text-3xl font-bold tracking-tight">Frequently asked</h2>
      </div>
      <div className="space-y-3">
        {FAQ.map(([q, a]) => (
          <details key={q} data-faq-item className="group aura-border rounded-2xl bg-card/40 backdrop-blur-xl">
            <summary className="flex cursor-pointer list-none items-center justify-between gap-4 px-5 py-4 font-medium [&::-webkit-details-marker]:hidden">
              {q}
              <ChevronDown className="h-4 w-4 shrink-0 text-muted-foreground transition-transform duration-300 group-open:rotate-180" aria-hidden />
            </summary>
            <p className="px-5 pb-5 text-sm leading-relaxed text-muted-foreground">{a}</p>
          </details>
        ))}
      </div>
    </section>
  );
}
