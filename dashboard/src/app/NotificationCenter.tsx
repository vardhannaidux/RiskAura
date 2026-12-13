import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, Bell, BellRing, Info, OctagonAlert } from "lucide-react";
import { useEffect, useRef } from "react";
import { toast } from "sonner";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/menu";
import { timeAgo } from "@/lib/format";
import type { AlertEvent } from "@/lib/types";
import { useLiveStore } from "@/store/live";

const SEV = {
  CRITICAL: { Icon: OctagonAlert, cls: "text-danger", label: "Critical" },
  HIGH: { Icon: AlertTriangle, cls: "text-danger", label: "High" },
  MEDIUM: { Icon: AlertTriangle, cls: "text-warn", label: "Medium" },
  LOW: { Icon: Info, cls: "text-info", label: "Low" },
} as const;

function AlertRow({ a }: { a: AlertEvent }) {
  const s = SEV[a.severity] ?? SEV.LOW;
  return (
    <li className="flex gap-3 px-3 py-2.5">
      <s.Icon className={`mt-0.5 h-4 w-4 shrink-0 ${s.cls}`} aria-hidden />
      <div className="min-w-0 text-sm">
        <p className="leading-snug">{a.summary}</p>
        <p className="mt-0.5 text-xs text-muted-foreground">{s.label} · {a.kind.replace("_", " ").toLowerCase()} · {timeAgo(a.created_at)}</p>
      </div>
    </li>
  );
}

/** Bell with unread count; HIGH/CRITICAL alerts also pop a toast. */
export function NotificationCenter() {
  const alerts = useLiveStore((s) => s.alerts);
  const unread = useLiveStore((s) => s.unreadAlerts);
  const markRead = useLiveStore((s) => s.markAlertsRead);
  const seen = useRef(new Set<string>());

  useEffect(() => {
    for (const a of alerts.slice(0, 5)) {
      if (seen.current.has(a.alert_id)) continue;
      seen.current.add(a.alert_id);
      if (a.severity === "HIGH" || a.severity === "CRITICAL") toast.error(a.summary, { description: `${a.severity} alert` });
    }
  }, [alerts]);

  return (
    <Popover onOpenChange={(o) => o && markRead()}>
      <PopoverTrigger asChild>
        <button aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}
          className="relative rounded-md p-2 text-muted-foreground hover:bg-muted hover:text-foreground">
          {unread ? <BellRing className="h-4 w-4" aria-hidden /> : <Bell className="h-4 w-4" aria-hidden />}
          {unread > 0 && (
            <span className="tabular absolute -right-0.5 -top-0.5 grid h-4 min-w-4 place-items-center rounded-full bg-danger px-1 text-[10px] font-semibold text-white">
              {unread > 99 ? "99+" : unread}
            </span>
          )}
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-[22rem]">
        <div className="flex items-center justify-between border-b border-border px-3 py-2">
          <p className="text-sm font-medium">Alerts</p>
          <p className="text-xs text-muted-foreground">{alerts.length} this session</p>
        </div>
        {alerts.length === 0 ? (
          <p className="px-3 py-8 text-center text-sm text-muted-foreground">No alerts yet. Declines, mule rings and drift appear here.</p>
        ) : (
          <ul className="max-h-96 divide-y divide-border overflow-y-auto" aria-label="Recent alerts">
            <AnimatePresence initial={false}>
              {alerts.slice(0, 30).map((a) => (
                <motion.div key={a.alert_id} initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.15 }}>
                  <AlertRow a={a} />
                </motion.div>
              ))}
            </AnimatePresence>
          </ul>
        )}
      </PopoverContent>
    </Popover>
  );
}
