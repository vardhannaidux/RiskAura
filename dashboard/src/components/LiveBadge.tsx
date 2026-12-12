import type { LiveStatus } from "@/lib/live";
import { cn } from "@/lib/utils";

const TEXT: Record<LiveStatus, string> = {
  "no-token": "signed out",
  connecting: "connecting…",
  open: "live",
  closed: "reconnecting…",
};

export function LiveBadge({ status }: { status: LiveStatus }) {
  return (
    <span
      aria-label={`feed ${TEXT[status]}`}
      className={cn(
        "rounded-full px-2 py-0.5 text-xs",
        status === "open" ? "bg-green-500/15 text-green-500" : "bg-muted text-muted-foreground",
      )}
    >
      {TEXT[status]}
    </span>
  );
}
