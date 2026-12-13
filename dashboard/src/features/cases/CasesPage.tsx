import { useAutoAnimate } from "@formkit/auto-animate/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Hand, RefreshCw, XCircle } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { RoleGate } from "@/app/guards";
import { PageHeader } from "@/components/shared/PageHeader";
import { Empty, ErrorState, Loading } from "@/components/shared/States";
import { RiskMeter } from "@/components/shared/Status";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Badge, type BadgeTone, Tabs, TabsList, TabsTrigger } from "@/components/ui/misc";
import { formatNumber, timeAgo } from "@/lib/format";
import { assignCase, labelCase, listCases } from "@/lib/cases";
import { MOTION_MS, prefersReducedMotion } from "@/lib/motion";
import type { CaseRow, CaseStatus } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useAuthStore } from "@/store/auth";
import { useLiveStore } from "@/store/live";
import { CaseEvidence } from "./CaseEvidence";
import { LabelDialog, type LabelForm } from "./LabelDialog";
import { ShieldHero } from "@/components/aura/heroes/ShieldHero";

const TABS: { value: string; status: CaseStatus | null; label: string }[] = [
  { value: "OPEN", status: "OPEN", label: "Open" },
  { value: "IN_REVIEW", status: "IN_REVIEW", label: "In review" },
  { value: "CONFIRMED_FRAUD", status: "CONFIRMED_FRAUD", label: "Confirmed fraud" },
  { value: "FALSE_POSITIVE", status: "FALSE_POSITIVE", label: "False positive" },
  { value: "ALL", status: null, label: "All" },
];
const STATUS_TONE: Record<CaseStatus, BadgeTone> = { OPEN: "primary", IN_REVIEW: "warn", CONFIRMED_FRAUD: "danger", FALSE_POSITIVE: "ok" };

export default function CasesPage() {
  const [params, setParams] = useSearchParams();
  const [tab, setTab] = useState(params.get("status") ?? "OPEN");
  const [evidence, setEvidence] = useState<CaseRow | null>(null);
  const [labelling, setLabelling] = useState<{ c: CaseRow; fraud: boolean } | null>(null);
  const me = useAuthStore((s) => s.session?.username);
  const qc = useQueryClient();
  const status = TABS.find((t) => t.value === tab)?.status ?? null;
  const cases = useQuery({ queryKey: ["cases", tab], queryFn: () => listCases(status, 200), refetchInterval: 20_000 });

  // Real-time: an analyst label anywhere (labels topic) refreshes the queue
  const lastLabel = useLiveStore((s) => s.labels[0]?.labelled_at);
  useEffect(() => { if (lastLabel) qc.invalidateQueries({ queryKey: ["cases"] }); }, [lastLabel, qc]);

  const wanted = params.get("case");
  useEffect(() => {
    if (wanted && cases.data) setEvidence(cases.data.find((c) => c.case_id === wanted) ?? null);
  }, [wanted, cases.data]);

  const assign = useMutation({
    mutationFn: (c: CaseRow) => assignCase(c.case_id),
    onSuccess: (c) => { toast.success(`${c.case_id} assigned to you`); qc.invalidateQueries({ queryKey: ["cases"] }); },
    onError: (e: Error) => toast.error(e.message),
  });
  const label = useMutation({
    mutationFn: ({ c, fraud, f }: { c: CaseRow; fraud: boolean; f: LabelForm }) => labelCase(c.case_id, fraud, f.fraudType || undefined, f.notes || undefined),
    onSuccess: (c) => {
      toast.success(`${c.case_id} labelled ${c.status === "CONFIRMED_FRAUD" ? "fraud" : "not fraud"}`);
      setLabelling(null);
      qc.invalidateQueries({ queryKey: ["cases"] });
    },
    onError: (e: Error) => toast.error(e.message),
  });

  const rows = useMemo(() => [...(cases.data ?? [])].sort((a, b) => b.priority - a.priority), [cases.data]);
  const [listRef, enable] = useAutoAnimate<HTMLUListElement>({ duration: MOTION_MS });
  useEffect(() => enable(!prefersReducedMotion()), [enable]);

  return (
    <div className="space-y-4">
      <PageHeader art={<ShieldHero />} title="Cases" description="REVIEW decisions become cases. The queue puts the most uncertain first, where an analyst's label teaches the model the most."
        actions={<Button variant="outline" size="sm" onClick={() => cases.refetch()}><RefreshCw className={cn("h-3.5 w-3.5", cases.isFetching && "animate-spin")} aria-hidden />Refresh</Button>} />
      <Tabs value={tab} onValueChange={(v) => { setTab(v); const p = new URLSearchParams(params); p.set("status", v); setParams(p, { replace: true }); }}>
        <TabsList aria-label="Case status">{TABS.map((t) => <TabsTrigger key={t.value} value={t.value}>{t.label}</TabsTrigger>)}</TabsList>
      </Tabs>

      {cases.isLoading ? <Loading rows={6} label="Loading cases" /> : cases.isError ? <ErrorState error={cases.error} onRetry={() => cases.refetch()} />
        : rows.length === 0 ? <Empty title="No cases here">REVIEW decisions open cases automatically. Launch a scenario in the Attack simulator to create some.</Empty>
        : (
        <Card className="overflow-hidden">
          <p className="border-b border-border px-4 py-2 text-xs text-muted-foreground">{formatNumber(rows.length)} cases, highest priority first</p>
          <ul ref={listRef} className="divide-y divide-border" aria-label="Case queue">
            {rows.map((c) => {
              const open = c.status === "OPEN" || c.status === "IN_REVIEW";
              const mine = c.assigned_to === me;
              return (
                <li key={c.case_id} className="flex flex-wrap items-center gap-4 px-4 py-3 hover:bg-muted/30">
                  <button onClick={() => setEvidence(c)} className="min-w-0 flex-1 text-left" aria-label={`Open evidence for ${c.case_id}`}>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-sm">{c.case_id}</span>
                      <Badge tone={STATUS_TONE[c.status]}>{c.status.replace("_", " ").toLowerCase()}</Badge>
                      {c.assigned_to && <span className="text-xs text-muted-foreground">{mine ? "assigned to you" : `· ${c.assigned_to}`}</span>}
                      <span className="text-xs text-muted-foreground">· {timeAgo(c.created_at)}</span>
                    </div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-4 text-xs text-muted-foreground">
                      <RiskMeter score={c.risk_score} />
                      <span className="tabular">priority {c.priority.toFixed(2)}</span>
                      <span>payer {c.payer_id}</span>
                      <span className="truncate">{c.reason_codes[0] ?? ""}</span>
                    </div>
                  </button>
                  {open && (
                    <RoleGate need="analyst" fallback={<span className="text-xs text-muted-foreground">view only</span>}>
                      <div className="flex gap-2">
                        {c.status === "OPEN" && (
                          <Button size="sm" variant="outline" disabled={assign.isPending} onClick={() => assign.mutate(c)}><Hand className="h-3.5 w-3.5" aria-hidden />Take</Button>
                        )}
                        <Button size="sm" variant="destructive" onClick={() => setLabelling({ c, fraud: true })}><XCircle className="h-3.5 w-3.5" aria-hidden />Fraud</Button>
                        <Button size="sm" variant="outline" onClick={() => setLabelling({ c, fraud: false })}><CheckCircle2 className="h-3.5 w-3.5" aria-hidden />Not fraud</Button>
                      </div>
                    </RoleGate>
                  )}
                </li>
              );
            })}
          </ul>
        </Card>
      )}
      <CaseEvidence c={evidence} onClose={() => { setEvidence(null); const p = new URLSearchParams(params); p.delete("case"); setParams(p, { replace: true }); }} />
      {labelling && (
        <LabelDialog open isFraud={labelling.fraud} caseId={labelling.c.case_id} busy={label.isPending}
          onCancel={() => setLabelling(null)} onConfirm={(f) => label.mutate({ c: labelling.c, fraud: labelling.fraud, f })} />
      )}
    </div>
  );
}
