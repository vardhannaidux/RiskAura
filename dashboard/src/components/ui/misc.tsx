import * as S from "@radix-ui/react-switch";
import * as Tb from "@radix-ui/react-tabs";
import * as React from "react";
import { cn } from "@/lib/utils";

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("animate-pulse rounded-md bg-muted/70 motion-reduce:animate-none", className)} />;
}

const BADGE = {
  neutral: "bg-muted text-muted-foreground",
  primary: "bg-primary/15 text-primary",
  secondary: "bg-secondary/15 text-secondary",
  ok: "bg-ok/15 text-ok",
  warn: "bg-warn/15 text-warn",
  danger: "bg-danger/15 text-danger",
} as const;
export type BadgeTone = keyof typeof BADGE;
export function Badge({ tone = "neutral", className, ...p }: React.HTMLAttributes<HTMLSpanElement> & { tone?: BadgeTone }) {
  return <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium", BADGE[tone], className)} {...p} />;
}

export const Input = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(
  ({ className, ...p }, ref) => (
    <input ref={ref}
      className={cn("h-9 w-full rounded-md border border-border bg-surface px-3 text-sm placeholder:text-muted-foreground/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50", className)}
      {...p} />
  ),
);
Input.displayName = "Input";

export const Select = React.forwardRef<HTMLSelectElement, React.SelectHTMLAttributes<HTMLSelectElement>>(
  ({ className, ...p }, ref) => (
    <select ref={ref}
      className={cn("h-9 rounded-md border border-border bg-surface px-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring", className)}
      {...p} />
  ),
);
Select.displayName = "Select";

export function Switch({ className, ...p }: React.ComponentProps<typeof S.Root>) {
  return (
    <S.Root className={cn("relative h-5 w-9 shrink-0 rounded-full bg-muted transition-colors data-[state=checked]:bg-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring", className)} {...p}>
      <S.Thumb className="block h-4 w-4 translate-x-0.5 rounded-full bg-white shadow transition-transform data-[state=checked]:translate-x-[1.1rem]" />
    </S.Root>
  );
}

export const Tabs = Tb.Root;
export const TabsList = ({ className, ...p }: React.ComponentProps<typeof Tb.List>) => (
  <Tb.List className={cn("inline-flex items-center gap-1 rounded-lg border border-border bg-surface p-1", className)} {...p} />
);
export const TabsTrigger = ({ className, ...p }: React.ComponentProps<typeof Tb.Trigger>) => (
  <Tb.Trigger className={cn("rounded-md px-3 py-1.5 text-sm text-muted-foreground transition-colors hover:text-foreground data-[state=active]:bg-muted data-[state=active]:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring", className)} {...p} />
);
export const TabsContent = ({ className, ...p }: React.ComponentProps<typeof Tb.Content>) => (
  <Tb.Content className={cn("mt-4 focus-visible:outline-none", className)} {...p} />
);
