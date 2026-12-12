import { useState } from "react";
import { LiveBadge } from "@/components/LiveBadge";
import { SignIn } from "@/components/SignIn";
import { CASE_API_URL } from "@/lib/cases";
import { type LiveFeed, useLiveFeed } from "@/lib/live";
import { cn } from "@/lib/utils";

const TONE = { APPROVE: "text-ok", REVIEW: "text-warn", DECLINE: "text-danger" } as const;

export function TransactionsTable({ feed }: { feed: LiveFeed }) {
  if (!feed.decisions.length) {
    return <p className="text-sm text-muted-foreground">Waiting for decisions on txn.decision…</p>;
  }
  return (
    <table className="w-full text-left text-sm">
      <thead className="text-muted-foreground">
        <tr><th className="py-2">Txn</th><th>Payer</th><th>Decision</th><th>Score</th><th>Latency</th><th>Reasons</th></tr>
      </thead>
      <tbody>
        {feed.decisions.map((d) => (
          <tr key={d.txn_id} className="border-t border-border">
            <td className="py-2">{d.txn_id}</td>
            <td>{d.payer_id}</td>
            <td className={cn("font-medium", TONE[d.decision])}>{d.decision}{d.degraded ? " (rules only)" : ""}</td>
            <td>{d.risk_score.toFixed(2)}</td>
            <td>{d.latency_ms.toFixed(0)} ms</td>
            <td>{d.reason_codes.join(", ") || "—"}</td>
          </tr>
        ))}
      </tbody>
    </table>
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
