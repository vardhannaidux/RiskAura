import { RINGS } from "@/lib/placeholder";

export default function Graph() {
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Mule rings</h1>
      <p className="text-sm text-muted-foreground">Graph view comes later; ring summaries below are placeholders.</p>
      <ul className="space-y-2">
        {RINGS.map((r) => (
          <li key={r.ring_id} className="rounded-lg border border-border p-4 text-sm">
            Ring {r.ring_id}: {r.accounts} accounts, flow-through {r.flow_through}, ₹{r.total_inr.toLocaleString("en-IN")}
          </li>
        ))}
      </ul>
    </div>
  );
}
