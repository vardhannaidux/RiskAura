import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  type ColumnDef, flexRender, getCoreRowModel, type SortingState, useReactTable, type VisibilityState,
} from "@tanstack/react-table";
import { useVirtualizer } from "@tanstack/react-virtual";
import { ArrowDown, ArrowUp, ArrowUpDown, ChevronLeft, ChevronRight, Columns3, RefreshCw, Search, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { PageHeader } from "@/components/shared/PageHeader";
import { Empty, ErrorState, Loading } from "@/components/shared/States";
import { DecisionBadge, RiskMeter } from "@/components/shared/Status";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuTrigger } from "@/components/ui/menu";
import { Input, Select } from "@/components/ui/misc";
import { formatInr, formatIst, formatMs, formatNumber } from "@/lib/format";
import type { Decision } from "@/lib/types";
import { cn } from "@/lib/utils";
import { listTransactions, type TxnPage, type TxnQuery, type TxnRow } from "@/services/endpoints";
import { useLiveStore } from "@/store/live";
import { TxnDetail } from "./TxnDetail";
import { FlowHero } from "@/components/aura/heroes/FlowHero";

const RANGES = { "15m": 15 * 60_000, "1h": 3_600_000, "24h": 86_400_000, all: 0 } as const;
type Range = keyof typeof RANGES;
const SORTABLE = new Set(["event_time", "amount", "risk_score"]);

function useDebounced<T>(v: T, ms = 300): T {
  const [d, setD] = useState(v);
  useEffect(() => {
    const t = setTimeout(() => setD(v), ms);
    return () => clearTimeout(t);
  }, [v, ms]);
  return d;
}

const columns: ColumnDef<TxnRow>[] = [
  { id: "event_time", header: "Time (IST)", size: 170, cell: ({ row }) => <span className="tabular whitespace-nowrap">{formatIst(row.original.event_time)}</span> },
  // the id is a real button, so every row is reachable and openable from the keyboard
  { id: "txn_id", header: "Transaction", size: 200, cell: ({ row }) => (
    <button type="button" className="truncate font-mono text-xs text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      aria-label={`Open transaction ${row.original.txn_id}`}>{row.original.txn_id}</button>) },
  { id: "payer_id", header: "Payer", size: 110, cell: ({ row }) => row.original.payer_id },
  { id: "payee_id", header: "Payee", size: 110, cell: ({ row }) => row.original.payee_id },
  { id: "amount", header: "Amount", size: 120, cell: ({ row }) => <span className="tabular">{formatInr(row.original.amount, true)}</span> },
  { id: "risk_score", header: "Risk", size: 120, cell: ({ row }) => <RiskMeter score={row.original.risk_score} /> },
  { id: "decision", header: "Decision", size: 120, cell: ({ row }) => <DecisionBadge decision={row.original.decision} degraded={row.original.degraded} /> },
  { id: "reason_codes", header: "Reasons", size: 280, cell: ({ row }) => (
    <span className="block truncate text-muted-foreground" title={row.original.reason_codes.join(", ")}>{row.original.reason_codes[0] ?? "—"}
      {row.original.reason_codes.length > 1 && <span className="ml-1 text-xs">+{row.original.reason_codes.length - 1}</span>}</span>) },
  { id: "latency_ms", header: "Latency", size: 90, cell: ({ row }) => <span className="tabular">{formatMs(row.original.latency_ms)}</span> },
  { id: "model_version", header: "Model", size: 150, cell: ({ row }) => <span className="truncate font-mono text-2xs text-muted-foreground">{row.original.model_version ?? "—"}</span> },
  { id: "city", header: "City", size: 110, cell: ({ row }) => row.original.city ?? "—" },
  { id: "channel", header: "Channel", size: 90, cell: ({ row }) => row.original.channel ?? "—" },
];

export default function TransactionsPage() {
  const [params, setParams] = useSearchParams();
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [search, setSearch] = useState(params.get("q") ?? "");
  const [decision, setDecision] = useState<Decision | "">((params.get("decision") as Decision) ?? "");
  const [minScore, setMinScore] = useState(params.get("min_score") ?? "");
  const [range, setRange] = useState<Range>((params.get("range") as Range) ?? "all");
  const [sorting, setSorting] = useState<SortingState>([{ id: "event_time", desc: true }]);
  const [visibility, setVisibility] = useState<VisibilityState>({ city: false, channel: false, model_version: false });
  const [fetchedAt, setFetchedAt] = useState(Date.now());
  const q = useDebounced(search.trim());
  const openTxn = params.get("txn");

  useEffect(() => setPage(1), [q, decision, minScore, range, pageSize, sorting]);

  const query: TxnQuery = {
    page, page_size: pageSize,
    sort: (sorting[0]?.id as TxnQuery["sort"]) ?? "event_time", order: sorting[0]?.desc === false ? "asc" : "desc",
    ...(q ? { q } : {}), ...(decision ? { decision } : {}),
    ...(minScore ? { min_score: Number(minScore) } : {}),
    ...(RANGES[range] ? { since: Date.now() - RANGES[range] } : {}),
  };
  const res = useQuery<TxnPage>({
    queryKey: ["transactions", { ...query, since: range }],
    queryFn: ({ signal }) => listTransactions(query, { signal }).then((r) => { setFetchedAt(Date.now()); return r; }),
    placeholderData: keepPreviousData,
  });
  const fresh = useLiveStore((s) => s.decisions.filter((d) => d.decided_at > fetchedAt).length);

  const table = useReactTable({
    data: res.data?.items ?? [], columns, state: { sorting, columnVisibility: visibility },
    onSortingChange: (u) => setSorting((old) => {
      const next = typeof u === "function" ? u(old) : u;
      return next.filter((s) => SORTABLE.has(s.id)).slice(0, 1);   // the API sorts on one column
    }),
    onColumnVisibilityChange: setVisibility, manualSorting: true, manualPagination: true,
    getCoreRowModel: getCoreRowModel(), getRowId: (r) => r.txn_id,
  });

  const scroller = useRef<HTMLDivElement>(null);
  const rows = table.getRowModel().rows;
  const virt = useVirtualizer({ count: rows.length, getScrollElement: () => scroller.current, estimateSize: () => 44, overscan: 8,
    initialRect: { width: 1200, height: 640 } });
  // Virtualise only long pages (100/200 rows); short pages render directly, so a not-yet-measured or
  // zero-height container (first paint, printing) can never show an empty table.
  const virtual = rows.length > 60;
  const items = virtual ? virt.getVirtualItems() : rows.map((_, i) => ({ index: i, start: i * 44, size: 44 }));
  const total = res.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const open = (id: string | null) => {
    const p = new URLSearchParams(params);
    if (id) p.set("txn", id); else p.delete("txn");
    setParams(p, { replace: true });
  };
  const filtersOn = !!(q || decision || minScore || range !== "all");

  return (
    <div className="space-y-4">
      <PageHeader art={<FlowHero />} title="Transactions" description="Every payment the pipeline has seen, joined with its decision. Filter, sort and open any row for the full explanation." />

      <Card className="p-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-[14rem] flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" aria-hidden />
            <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search txn, payer or payee id" className="pl-8" aria-label="Search transactions" maxLength={64} />
          </div>
          <Select aria-label="Decision" value={decision} onChange={(e) => setDecision(e.target.value as Decision | "")}>
            <option value="">All decisions</option><option value="APPROVE">Approve</option><option value="REVIEW">Review</option><option value="DECLINE">Decline</option>
          </Select>
          <Select aria-label="Minimum risk score" value={minScore} onChange={(e) => setMinScore(e.target.value)}>
            <option value="">Any risk</option><option value="0.35">Risk ≥ 0.35</option><option value="0.5">Risk ≥ 0.50</option><option value="0.8">Risk ≥ 0.80</option>
          </Select>
          <Select aria-label="Time range" value={range} onChange={(e) => setRange(e.target.value as Range)}>
            <option value="15m">Last 15 min</option><option value="1h">Last hour</option><option value="24h">Last 24 h</option><option value="all">All retained</option>
          </Select>
          {filtersOn && (
            <Button variant="ghost" size="sm" onClick={() => { setSearch(""); setDecision(""); setMinScore(""); setRange("all"); }}>
              <X className="h-3.5 w-3.5" aria-hidden />Clear
            </Button>
          )}
          <DropdownMenu>
            <DropdownMenuTrigger asChild><Button variant="outline" size="sm"><Columns3 className="h-3.5 w-3.5" aria-hidden />Columns</Button></DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuLabel>Show columns</DropdownMenuLabel>
              {table.getAllLeafColumns().map((c) => (
                <DropdownMenuItem key={c.id} onSelect={(e) => { e.preventDefault(); c.toggleVisibility(); }}>
                  <input type="checkbox" readOnly checked={c.getIsVisible()} className="accent-[hsl(var(--primary))]" aria-hidden />
                  {String(c.columnDef.header)}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
          <Button variant="outline" size="icon-sm" aria-label="Refresh" onClick={() => res.refetch()}>
            <RefreshCw className={cn("h-3.5 w-3.5", res.isFetching && "animate-spin")} aria-hidden />
          </Button>
        </div>
      </Card>

      {fresh > 0 && (
        <button onClick={() => { setPage(1); res.refetch(); }}
          className="w-full rounded-md border border-primary/30 bg-primary/10 px-3 py-2 text-sm text-primary animate-slide-in hover:bg-primary/15">
          {formatNumber(fresh)} new decision{fresh === 1 ? "" : "s"} since this list loaded. Show them
        </button>
      )}

      <Card className="overflow-hidden">
        {res.isLoading ? <div className="p-4"><Loading rows={8} label="Loading transactions" /></div>
          : res.isError ? <div className="p-4"><ErrorState error={res.error} onRetry={() => res.refetch()} /></div>
          : rows.length === 0 ? <div className="p-4"><Empty title={filtersOn ? "No transactions match these filters" : "No transactions yet"}>
              {filtersOn ? "Widen the time range or clear a filter." : "Transactions appear here once traffic flows through the gateway."}</Empty></div>
          : (
          <div ref={scroller} className="max-h-[65vh] overflow-auto" role="region" aria-label="Transactions table"
            // a scrollable region must be focusable so keyboard users can scroll it (WCAG 2.1.1)
            // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
            tabIndex={0}>
            <table className="w-full min-w-[960px] table-fixed text-left text-sm" aria-rowcount={total}>
              <thead className="sticky top-0 z-10 bg-elevated/95 text-xs text-muted-foreground backdrop-blur">
                {table.getHeaderGroups().map((hg) => (
                  <tr key={hg.id}>
                    {hg.headers.map((h) => {
                      const sortable = SORTABLE.has(h.column.id);
                      const dir = h.column.getIsSorted();
                      return (
                        <th key={h.id} style={{ width: h.getSize() }} className="px-3 py-2 font-medium"
                          aria-sort={dir === "asc" ? "ascending" : dir === "desc" ? "descending" : sortable ? "none" : undefined}>
                          {sortable ? (
                            <button className="inline-flex items-center gap-1 hover:text-foreground" onClick={h.column.getToggleSortingHandler()}>
                              {flexRender(h.column.columnDef.header, h.getContext())}
                              {dir === "asc" ? <ArrowUp className="h-3 w-3" aria-hidden /> : dir === "desc" ? <ArrowDown className="h-3 w-3" aria-hidden /> : <ArrowUpDown className="h-3 w-3 opacity-40" aria-hidden />}
                            </button>
                          ) : flexRender(h.column.columnDef.header, h.getContext())}
                        </th>
                      );
                    })}
                  </tr>
                ))}
              </thead>
              <tbody style={{ height: virtual ? virt.getTotalSize() : rows.length * 44, position: "relative" }}>
                {items.map((v) => {
                  const r = rows[v.index];
                  return (
                    <tr key={r.id} data-index={v.index} onClick={() => open(r.original.txn_id)}
                      className="absolute left-0 flex w-full cursor-pointer border-t border-border hover:bg-muted/40 focus-within:bg-muted/50"
                      style={{ transform: `translateY(${v.start}px)`, height: v.size }}>
                      {r.getVisibleCells().map((c) => (
                        <td key={c.id} style={{ width: c.column.getSize() }} className="flex shrink-0 items-center overflow-hidden px-3">
                          {flexRender(c.column.columnDef.cell, c.getContext())}
                        </td>
                      ))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border px-3 py-2 text-sm text-muted-foreground">
          <span className="tabular">{formatNumber(total)} transactions · page {page} of {formatNumber(pages)}</span>
          <div className="flex items-center gap-2">
            <Select aria-label="Rows per page" value={pageSize} onChange={(e) => setPageSize(Number(e.target.value))}>
              {[25, 50, 100, 200].map((n) => <option key={n} value={n}>{n} / page</option>)}
            </Select>
            <Button variant="outline" size="icon-sm" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}><ChevronLeft className="h-4 w-4" aria-hidden /></Button>
            <Button variant="outline" size="icon-sm" aria-label="Next page" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}><ChevronRight className="h-4 w-4" aria-hidden /></Button>
          </div>
        </div>
      </Card>
      <TxnDetail txnId={openTxn} onClose={() => open(null)} />
    </div>
  );
}
