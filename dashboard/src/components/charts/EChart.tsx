import { BarChart, GaugeChart, HeatmapChart, LineChart, ScatterChart } from "echarts/charts";
import {
  DataZoomComponent, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent, VisualMapComponent,
} from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import ReactEChartsCore from "echarts-for-react/lib/core";
import type { EChartsOption } from "echarts";
import { useMemo } from "react";
import { prefersReducedMotion } from "@/lib/motion";
import { useUiStore } from "@/store/ui";
import { tok } from "./tokens";

// Only the chart types this app draws are registered (tree-shaken), not the whole of ECharts.
echarts.use([BarChart, LineChart, HeatmapChart, GaugeChart, ScatterChart, GridComponent, TooltipComponent,
  LegendComponent, DataZoomComponent, MarkLineComponent, VisualMapComponent, CanvasRenderer]);

/**
 * Themed ECharts canvas. `option` should be memoised by the caller; updates merge into the existing chart
 * (no full redraw), and animation is off under reduced motion.
 */
export function EChart({ option, height = 260, label, className }: { option: EChartsOption; height?: number; label: string; className?: string }) {
  const theme = useUiStore((s) => s.theme);
  const motion = useUiStore((s) => s.motion);
  const themed = useMemo<EChartsOption>(() => {
    const text = tok("muted-foreground");
    const line = tok("border");
    const axis = { axisLabel: { color: text, fontSize: 11 }, axisLine: { lineStyle: { color: line } }, splitLine: { lineStyle: { color: tok("border", 0.5) } } };
    const animate = !(prefersReducedMotion() || motion === "reduced");
    return {
      animation: animate,
      animationDuration: 250,
      animationDurationUpdate: 250,
      textStyle: { fontFamily: "Inter Variable, Inter, sans-serif" },
      tooltip: { backgroundColor: tok("elevated"), borderColor: tok("border"), textStyle: { color: tok("foreground"), fontSize: 12 } },
      legend: { textStyle: { color: text } },
      ...option,
      xAxis: Array.isArray(option.xAxis) ? option.xAxis.map((a) => ({ ...axis, ...a })) : option.xAxis ? { ...axis, ...option.xAxis } : undefined,
      yAxis: Array.isArray(option.yAxis) ? option.yAxis.map((a) => ({ ...axis, ...a })) : option.yAxis ? { ...axis, ...option.yAxis } : undefined,
    } as EChartsOption;
    // theme is a dependency so token colours are re-read after a theme switch
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [option, theme, motion]);
  return (
    <div role="img" aria-label={label} className={className}>
      <ReactEChartsCore echarts={echarts} option={themed} style={{ height }} lazyUpdate opts={{ renderer: "canvas" }} />
    </div>
  );
}
