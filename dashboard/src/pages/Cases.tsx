import { Button } from "@/components/ui/button";
import { CASES } from "@/lib/placeholder";

export default function Cases() {
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Case queue</h1>
      <p className="text-sm text-muted-foreground">Most uncertain first (active-learning priority).</p>
      {CASES.map((c) => (
        <div key={c.case_id} className="flex items-center justify-between rounded-lg border border-border p-4">
          <div>
            <div className="font-medium">{c.case_id}</div>
            <div className="text-sm text-muted-foreground">score {c.risk_score} · priority {c.priority}</div>
          </div>
          <div className="flex gap-2">
            <Button size="sm" variant="destructive" disabled>Fraud</Button>
            <Button size="sm" variant="outline" disabled>Not fraud</Button>
          </div>
        </div>
      ))}
    </div>
  );
}
