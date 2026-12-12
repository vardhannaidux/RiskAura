import { useEffect, useState } from "react";
import { ChampionChallenger, CalibrationChart, ConfusionMatrix, PrCurveChart, PsiHeatmap } from "@/components/ModelCharts";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { type HealthState, loadModelHealth, PSI_BREACH } from "@/lib/modelHealth";

function Section({ title, children, empty }: { title: string; children: React.ReactNode; empty: boolean }) {
  return (
    <Card>
      <CardHeader><CardTitle>{title}</CardTitle></CardHeader>
      <CardContent>{empty ? <p className="text-sm text-muted-foreground">Not available yet. Run ml.evaluate and the drift job.</p> : children}</CardContent>
    </Card>
  );
}

/** Model health: PR curve, confusion matrix, calibration, PSI drift and champion vs challenger. */
export default function Models() {
  const [state, setState] = useState<HealthState | null>(null);

  useEffect(() => {
    let live = true;
    loadModelHealth().then((s) => live && setState(s));
    return () => {
      live = false;
    };
  }, []);

  if (!state) return <p className="text-sm text-muted-foreground">Loading model health…</p>;
  const d = state.data;
  const psi = d.psi;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold">Models and drift</h1>
        <span className="rounded-full border border-border px-2 py-0.5 text-xs">
          {state.source === "live" ? "Live" : "Sample data"}
        </span>
      </div>
      {state.source === "sample" && (
        <p role="status" className="text-sm text-muted-foreground">
          Model API unavailable{state.error ? ` (${state.error})` : ""}; showing bundled sample numbers.
          {d.note ? ` ${d.note}` : ""}
        </p>
      )}
      {d.combined && (
        <p className="text-sm">
          Combined PR-AUC <span className="font-semibold">{d.combined.pr_auc?.toFixed(3) ?? "—"}</span>
          {d.combined.test && (
            <> · fraud caught {((d.combined.test.fraud_caught_pct ?? 0) * 100).toFixed(1)}% · review rate{" "}
              {((d.combined.test.review_rate ?? 0) * 100).toFixed(2)}%</>
          )}
        </p>
      )}

      <div className="grid gap-4 md:grid-cols-2">
        <Section title="Precision-recall curve" empty={!d.pr_curve}>
          {d.pr_curve && <PrCurveChart curve={d.pr_curve} />}
        </Section>
        <Section title="Confusion matrix (review threshold)" empty={!d.confusion_matrix}>
          {d.confusion_matrix && <ConfusionMatrix cm={d.confusion_matrix} />}
        </Section>
        <Section title="Calibration" empty={!d.calibration_curve}>
          {d.calibration_curve && <CalibrationChart bins={d.calibration_curve} />}
        </Section>
        <Section title={`PSI per feature (breach > ${PSI_BREACH})`} empty={!psi}>
          {psi && (
            <div className="space-y-2">
              <PsiHeatmap psi={psi} />
              <p className="text-sm text-muted-foreground">
                {psi.drifted ? `Drift: ${psi.breaches.join(", ")}` : "No feature above the breach line."}
              </p>
            </div>
          )}
        </Section>
      </div>

      <Card>
        <CardHeader><CardTitle>Champion vs challenger</CardTitle></CardHeader>
        <CardContent>
          {d.champion_challenger ? (
            <ChampionChallenger champion={d.champion_challenger.champion} challenger={d.champion_challenger.challenger} />
          ) : (
            <p className="text-sm text-muted-foreground">Not available yet.</p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle>PR-AUC by layer (test)</CardTitle></CardHeader>
        <CardContent>
          <ul className="grid gap-1 text-sm md:grid-cols-2">
            {Object.entries(d.layers).map(([k, v]) => (
              <li key={k} className="flex justify-between">
                <span>{k}</span>
                <span className="font-medium">{v.pr_auc == null ? "—" : v.pr_auc.toFixed(3)}</span>
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>
    </div>
  );
}
