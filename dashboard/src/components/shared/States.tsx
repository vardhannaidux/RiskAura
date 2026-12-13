import { AlertOctagon, Inbox, Lock, RefreshCw, WifiOff } from "lucide-react";
import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/misc";
import { ApiError } from "@/lib/api";

/** Loading / error / empty / forbidden states with the same look everywhere. */
export function ErrorState({ error, onRetry, title = "Could not load this" }: { error: unknown; onRetry?: () => void; title?: string }) {
  const status = error instanceof ApiError ? error.status : 0;
  const msg = error instanceof Error ? error.message : String(error);
  const Icon = status === 403 ? Lock : status === 0 ? WifiOff : AlertOctagon;
  const heading = status === 403 ? "You don't have access to this" : status === 0 ? "Service unreachable" : title;
  return (
    <div role="alert" className="flex flex-col items-center gap-2 rounded-lg border border-danger/30 bg-danger/5 px-6 py-8 text-center">
      <Icon className="h-5 w-5 text-danger" aria-hidden />
      <p className="font-medium">{heading}</p>
      <p className="max-w-md text-sm text-muted-foreground">{msg}{status ? ` (HTTP ${status})` : ""}</p>
      {onRetry && status !== 403 && (
        <Button size="sm" variant="outline" onClick={onRetry}><RefreshCw className="h-3.5 w-3.5" aria-hidden />Retry</Button>
      )}
    </div>
  );
}

export function Empty({ title, children, icon: Icon = Inbox, action }: { title: string; children?: ReactNode; icon?: typeof Inbox; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 rounded-lg border border-dashed border-border px-6 py-10 text-center">
      <Icon className="h-5 w-5 text-muted-foreground" aria-hidden />
      <p className="font-medium">{title}</p>
      {children && <p className="max-w-md text-sm text-muted-foreground">{children}</p>}
      {action}
    </div>
  );
}

export function Loading({ rows = 4, label = "Loading" }: { rows?: number; label?: string }) {
  return (
    <div className="space-y-2" aria-busy="true" aria-label={label}>
      {Array.from({ length: rows }, (_, i) => <Skeleton key={i} className="h-9 w-full" />)}
    </div>
  );
}
