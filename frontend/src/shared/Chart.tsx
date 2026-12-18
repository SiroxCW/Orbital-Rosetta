import { BarChart, CustomChart, LineChart, ScatterChart } from "echarts/charts";
import {
  DataZoomComponent,
  GeoComponent,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  TitleComponent,
  TooltipComponent,
  VisualMapComponent,
} from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import type { EChartsOption } from "echarts";
import { useEffect, useRef } from "react";

// Only what the app draws is registered, which keeps the download small.
echarts.use([
  BarChart,
  CustomChart,
  LineChart,
  ScatterChart,
  DataZoomComponent,
  GeoComponent,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  TitleComponent,
  TooltipComponent,
  VisualMapComponent,
  CanvasRenderer,
]);

export { echarts };
export type { EChartsOption };

interface ChartProps {
  /** An ECharts option. Build it with the pieces of chartTheme.ts. */
  option: EChartsOption;
  /** What the chart shows, in one sentence, for people who cannot see it. */
  label: string;
  /** Height in pixels. The width follows the surrounding box. */
  height?: number;
  /** Width divided by height, instead of a fixed height. A world map has 2. */
  aspect?: number;
}

/** One ECharts chart that follows the size of its box. */
export function Chart({ option, label, height = 320, aspect }: ChartProps) {
  const box = useRef<HTMLDivElement>(null);
  const chart = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    if (box.current === null) {
      return;
    }
    const created = echarts.init(box.current, undefined, { renderer: "canvas" });
    chart.current = created;
    // A tab switch can queue a zero-size notification before React disposes the map.
    const observer = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width && entry.contentRect.height && entry.target.isConnected && !created.isDisposed()) {
        created.resize();
      }
    });
    observer.observe(box.current);
    return () => {
      observer.disconnect();
      created.dispose();
      chart.current = null;
    };
  }, []);

  useEffect(() => {
    // notMerge: a new option replaces the old one, so no series is left over.
    chart.current?.setOption(option, { notMerge: true });
  }, [option]);

  const size = aspect === undefined ? { height } : { aspectRatio: aspect };
  return <div ref={box} role="img" aria-label={label} style={size} />;
}
