import { TXNS } from "@/lib/placeholder";
import { cn } from "@/lib/utils";

const TONE = { APPROVE: "text-ok", REVIEW: "text-warn", DECLINE: "text-danger" } as const;

export default function Transactions() {
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Transactions</h1>
      <table className="w-full text-left text-sm">
        <thead className="text-muted-foreground">
          <tr><th className="py-2">Txn</th><th>Payer</th><th>Amount (₹)</th><th>Decision</th><th>Score</th><th>Reason</th></tr>
        </thead>
        <tbody>
          {TXNS.map((t) => (
            <tr key={t.txn_id} className="border-t border-border">
              <td className="py-2">{t.txn_id}</td><td>{t.payer_id}</td><td>{t.amount.toLocaleString("en-IN")}</td>
              <td className={cn("font-medium", TONE[t.decision])}>{t.decision}</td>
              <td>{t.risk_score.toFixed(2)}</td><td>{t.reason || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
