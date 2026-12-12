import { MODELS } from "@/lib/placeholder";

export default function Models() {
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Models and drift</h1>
      <ul className="space-y-2">
        {MODELS.map((m) => (
          <li key={m.version} className="rounded-lg border border-border p-4 text-sm">
            {m.name} {m.version} · {m.role} · PR-AUC not measured yet
          </li>
        ))}
      </ul>
    </div>
  );
}
