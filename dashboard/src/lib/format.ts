// Financial and time formatting used everywhere: INR with Indian digit grouping, times in IST.
const inr0 = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const inr2 = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 });
const num = new Intl.NumberFormat("en-IN");
const IST = "Asia/Kolkata";

/** ₹1,23,456 (whole rupees) or ₹1,234.50 with `paise`. */
export function formatInr(v: number | null | undefined, paise = false): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "—";
  return (paise ? inr2 : inr0).format(v);
}

/** Compact Indian units: ₹3.68 Cr, ₹4.95 L, ₹12.3K. */
export function formatInrCompact(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "—";
  const a = Math.abs(v);
  if (a >= 1e7) return `₹${(v / 1e7).toFixed(2)} Cr`;
  if (a >= 1e5) return `₹${(v / 1e5).toFixed(2)} L`;
  if (a >= 1e3) return `₹${(v / 1e3).toFixed(1)}K`;
  return formatInr(v);
}

export function formatNumber(v: number | null | undefined): string {
  return v === null || v === undefined || !Number.isFinite(v) ? "—" : num.format(v);
}

export function formatPct(v: number | null | undefined, digits = 1): string {
  return v === null || v === undefined || !Number.isFinite(v) ? "—" : `${(v * 100).toFixed(digits)}%`;
}

export function formatMs(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "—";
  return v < 10 ? `${v.toFixed(1)} ms` : `${Math.round(v)} ms`;
}

/** 13 Dec 2026, 21:04:05 IST */
export function formatIst(ms: number | null | undefined, withDate = true): string {
  if (!ms) return "—";
  const opts: Intl.DateTimeFormatOptions = withDate
    ? { timeZone: IST, day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }
    : { timeZone: IST, hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false };
  return `${new Intl.DateTimeFormat("en-IN", opts).format(new Date(ms))} IST`;
}

/** "12s ago", "4m ago", "3h ago" */
export function timeAgo(ms: number, now = Date.now()): string {
  const s = Math.max(0, Math.round((now - ms) / 1000));
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.round(s / 60)}m ago`;
  if (s < 86400) return `${Math.round(s / 3600)}h ago`;
  return `${Math.round(s / 86400)}d ago`;
}
