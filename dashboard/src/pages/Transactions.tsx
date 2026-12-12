import { useState } from "react";
import { Link } from "react-router-dom";
import { DecisionChip, ScoreBar } from "@/components/DecisionChip";
import { EmptyState } from "@/components/EmptyState";
import { LiveBadge } from "@/components/LiveBadge";
import { SignIn } from "@/components/SignIn";
import { CASE_API_URL } from "@/lib/cases";
import { type LiveFeed, useLiveFeed } from "@/lib/live";
import { cn } from "@/lib/utils";

const TONE = { APPROVE: "text-ok", REVIEW: "text-warn", DECLINE: "text-danger" } as const;

export function TransactionsTable({ feed }: { feed: LiveFeed }) {
  if (!feed.decisions.length) {
    return (
      <EmptyState title="Waiting for decisions on txn.decision…">
        The table fills as transactions are scored. Launch a scenario to generate traffic.
      </EmptyState>
    );
  }
  return (
    <div className="overflow-x-auto rounded-lg border border-border">
      <table className="w-full text-left text-sm">
        <thead className="bg-muted/40 text-xs uppercase tracking-wide text-muted-foreground">
          <tr>
            <th className="px-3 py-2">Txn</th><th className="px-3">Payer</th><th className="px-3">Decision</th>
            <th className="px-3">Risk</th><th className="px-3">Latency</th><th className="px-3">Reasons</th>
          </tr>
        </thead>
        <tbody>
          {feed.decisions.map((d) => (
            <tr key={d.txn_id} className="border-t border-border hover:bg-muted/30">
              <td className="px-3 py-2 font-mono text-xs">{d.txn_id}</td>
              <td className="px-3">
                <Link to={`/investigate?account=${encodeURIComponent(d.payer_id)}`} className="text-primary hover:underline">
                  {d.payer_id}
                </Link>
              </td>
              <td className={cn("px-3", TONE[d.decision])}><DecisionChip decision={d.decision} degraded={d.degraded} /></td>
              <td className="px-3"><ScoreBar score={d.risk_score} /></td>
              <td className="px-3 tabular-nums">{d.latency_ms.toFixed(0)} ms</td>
              <td className="max-w-md truncate px-3 text-muted-foreground" title={d.reason_codes.join(", ")}>
                {d.reason_codes.join(", ") || "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function Transactions() {
  const [, bump] = useState(0);
  const feed = useLiveFeed();
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <h1 className="text-2xl font-semibold">Transactions</h1>
        <LiveBadge status={feed.status} />
      </div>
      {feed.status === "no-token" ? (
        <SignIn base={CASE_API_URL} hint="Sign in to see the live feed." onSignedIn={() => bump((n) => n + 1)} />
      ) : (
        <TransactionsTable feed={feed} />
      )}
    </div>
  );
}
