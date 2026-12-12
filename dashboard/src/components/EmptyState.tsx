import { Crosshair } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

/** Friendly "nothing here yet" panel that points at the action that produces data. */
export function EmptyState({ title, children, action = true }: { title: string; children?: ReactNode; action?: boolean }) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-lg border border-dashed border-border px-6 py-10 text-center">
      <p className="font-medium">{title}</p>
      {children && <p className="max-w-md text-sm text-muted-foreground">{children}</p>}
      {action && (
        <Link to="/attacks"
          className="inline-flex items-center gap-2 rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-primary-foreground hover:bg-primary/90">
          <Crosshair className="h-4 w-4" aria-hidden /> Open the Attack lab
        </Link>
      )}
    </div>
  );
}
