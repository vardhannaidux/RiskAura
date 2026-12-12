import type { LucideIcon } from "lucide-react";
import { Area, AreaChart, ResponsiveContainer } from "recharts";
import { Card } from "@/components/ui/card";

/** KPI tile: label, big number, optional sparkline. Numbers never animate, so they stay readable live. */
export function StatTile({ label, value, hint, icon: Icon, series, tone = "primary" }: {
  label: string;
  value: string;
  hint?: string;
  icon: LucideIcon;
  series?: number[];
  tone?: "primary" | "warn" | "danger" | "ok";
}) {
  const color = `hsl(var(--${tone}))`;
  return (
    <Card className="relative overflow-hidden p-4">
      <div className="flex items-center justify-between text-sm text-muted-foreground">
        <span>{label}</span>
        <Icon className="h-4 w-4" style={{ color }} aria-hidden />
      </div>
      <div className="mt-2 text-2xl font-semibold tabular-nums md:text-3xl">{value}</div>
      {hint && <div className="mt-1 text-xs text-muted-foreground">{hint}</div>}
      {series && series.some((v) => v > 0) && (
        <div className="pointer-events-none mt-2 h-10" aria-hidden>
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={series.map((v, i) => ({ i, v }))} margin={{ top: 2, right: 0, bottom: 0, left: 0 }}>
              <Area type="monotone" dataKey="v" stroke={color} fill={color} fillOpacity={0.15}
                strokeWidth={1.5} isAnimationActive={false} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}
    </Card>
  );
}
