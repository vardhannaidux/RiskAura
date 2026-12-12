import ReactECharts from "echarts-for-react";
import {
  CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { MOTION_MS, prefersReducedMotion } from "@/lib/motion";
import { type CalibrationBin, type Confusion, type ModelRow, type PrCurve, type PsiBlock, PSI_BREACH } from "@/lib/modelHealth";

const pct = (x: number | null | undefined) => (x == null ? "—" : `${(x * 100).toFixed(1)}%`);
const num = (x: number | null | undefined, d = 3) => (x == null ? "—" : x.toFixed(d));

export function PrCurveChart({ curve }: { curve: PrCurve }) {
  const data = curve.recall.map((r, i) => ({ recall: r, precision: curve.precision[i] }));
  return (
    <ResponsiveContainer width="100%" height={260}>
      <LineChart data={data} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="var(--border, #d4d4d8)" />
        <XAxis dataKey="recall" type="number" domain={[0, 1]} tickFormatter={(v) => v.toFixed(1)} label={{ value: "Recall", position: "insideBottom", offset: -2 }} />
        <YAxis domain={[0, 1]} tickFormatter={(v) => v.toFixed(1)} label={{ value: "Precision", angle: -90, position: "insideLeft" }} />
        <Tooltip formatter={(v) => Number(v).toFixed(3)} />
        <Line type="monotone" dataKey="precision" name="Precision" dot={false} stroke="#2563eb" strokeWidth={2}
          isAnimationActive={!prefersReducedMotion()} animationDuration={MOTION_MS} />
      </LineChart>
    </ResponsiveContainer>
  );
}

export function ConfusionMatrix({ cm }: { cm: Confusion }) {
  const cells = [
    { label: "Actual fraud · flagged", v: cm.tp, tone: "bg-emerald-100 dark:bg-emerald-900" },
    { label: "Actual fraud · missed", v: cm.fn, tone: "bg-red-100 dark:bg-red-900" },
    { label: "Legit · flagged", v: cm.fp, tone: "bg-amber-100 dark:bg-amber-900" },
    { label: "Legit · passed", v: cm.tn, tone: "bg-muted" },
  ];
  return (
    <div className="space-y-2">
      <p className="text-sm text-muted-foreground">
        At review threshold {num(cm.threshold, 3)} · precision {pct(cm.precision)} · recall {pct(cm.recall)}
      </p>
      <div className="grid grid-cols-2 gap-2 text-center text-sm" role="table" aria-label="Confusion matrix">
        {cells.map((c) => (
          <div key={c.label} role="cell" className={`rounded-md p-4 ${c.tone}`}>
            <div className="text-xl font-semibold">{c.v.toLocaleString("en-IN")}</div>
            <div className="text-xs text-muted-foreground">{c.label}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

export function CalibrationChart({ bins }: { bins: CalibrationBin[] }) {
  const reduced = prefersReducedMotion();
  return (
    <ResponsiveContainer width="100%" height={260}>
      <LineChart data={bins} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="var(--border, #d4d4d8)" />
        <XAxis dataKey="predicted" type="number" domain={[0, 1]} tickFormatter={(v) => v.toFixed(1)} label={{ value: "Predicted", position: "insideBottom", offset: -2 }} />
        <YAxis domain={[0, 1]} tickFormatter={(v) => v.toFixed(1)} label={{ value: "Observed", angle: -90, position: "insideLeft" }} />
        <Tooltip formatter={(v) => Number(v).toFixed(3)} />
        <Legend />
        <ReferenceLine segment={[{ x: 0, y: 0 }, { x: 1, y: 1 }]} stroke="#9ca3af" strokeDasharray="4 4" label="perfect" />
        <Line type="monotone" dataKey="observed" name="Observed fraud rate" stroke="#16a34a" strokeWidth={2}
          isAnimationActive={!reduced} animationDuration={MOTION_MS} />
      </LineChart>
    </ResponsiveContainer>
  );
}

/** PSI per feature as a sorted bar chart (ECharts), worst first, with the 0.2 breach line. */
export function PsiHeatmap({ psi, top = 12 }: { psi: PsiBlock; top?: number }) {
  const feats = [...psi.features].filter((f) => f.psi !== null)
    .sort((a, b) => (b.psi ?? 0) - (a.psi ?? 0)).slice(0, top).reverse();   // ECharts draws bottom-up
  const reduced = prefersReducedMotion();
  const axisText = { color: "#94a3b8", fontSize: 11 };
  const option = {
    animation: !reduced,
    animationDuration: MOTION_MS,
    tooltip: {
      trigger: "item",
      formatter: (p: { name: string; value: number }) =>
        `${p.name}<br/>PSI ${p.value.toFixed(3)}${p.value > PSI_BREACH ? " (breach)" : ""}`,
    },
    grid: { left: 150, right: 40, top: 22, bottom: 24 },
    xAxis: { type: "value", axisLabel: axisText, splitLine: { lineStyle: { color: "#1e293b" } } },
    yAxis: { type: "category", data: feats.map((f) => f.name), axisLabel: axisText,
      axisLine: { lineStyle: { color: "#334155" } } },
    series: [{
      type: "bar",
      data: feats.map((f) => ({ value: f.psi ?? 0,
        itemStyle: { color: (f.psi ?? 0) > PSI_BREACH ? "#ef4444" : (f.psi ?? 0) > PSI_BREACH / 2 ? "#f59e0b" : "#22c55e",
                     borderRadius: [0, 3, 3, 0] } })),
      barMaxWidth: 14,
      label: { show: true, position: "right", color: "#cbd5e1", fontSize: 10,
        formatter: (p: { value: number }) => p.value.toFixed(2) },
      markLine: { symbol: "none", silent: true, data: [{ xAxis: PSI_BREACH }],
        lineStyle: { color: "#ef4444", type: "dashed" }, label: { formatter: "breach", color: "#ef4444" } },
    }],
  };
  return <ReactECharts option={option} style={{ height: Math.max(160, feats.length * 22 + 40) }} notMerge />;
}

export function ChampionChallenger({ champion, challenger }: { champion: ModelRow | null; challenger: ModelRow | null }) {
  const rows: [string, (m: ModelRow) => string][] = [
    ["Model", (m) => m.model],
    ["Validation PR-AUC", (m) => num(m.valid_pr_auc)],
    ["Test PR-AUC", (m) => num(m.test_pr_auc)],
    ["Recall @0.5% alerts", (m) => pct(m["recall_at_0.5pct"])],
    ["Recall @1% alerts", (m) => pct(m["recall_at_1pct"])],
  ];
  return (
    <div className="grid gap-4 md:grid-cols-2">
      {[champion, challenger].map((m, i) => (
        <div key={i} className="rounded-lg border border-border p-4 text-sm">
          <div className="mb-2 font-medium capitalize">{i === 0 ? "Champion" : "Challenger"}</div>
          {m ? (
            <dl className="grid grid-cols-2 gap-y-1">
              {rows.map(([label, f]) => (
                <div key={label} className="contents">
                  <dt className="text-muted-foreground">{label}</dt>
                  <dd className="text-right">{f(m)}</dd>
                </div>
              ))}
            </dl>
          ) : (
            <p className="text-muted-foreground">Not available yet.</p>
          )}
        </div>
      ))}
    </div>
  );
}
