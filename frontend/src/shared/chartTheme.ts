// The look of every chart. The colours are the ones of src/index.css, as
// values: a chart is drawn on a canvas, which cannot use CSS classes. Keep
// both files in step.

export const CHART = {
  surface: "#191919",
  raised: "#262626",
  line: "#303030",
  axis: "#474747",
  ink: "#efefef",
  muted: "#9c9c9c",
  accent: "#338ced",
  sunlit: "#d28e05",
  penumbra: "#e24d8b",
  eclipse: "#338ced",
  /** For values whose lighting is not known. */
  neutral: "#9c9c9c",
  /** The shade over the part of a map that has night. */
  night: "#000000",
} as const;

/**
 * One-hue ramps for a value on a scale, from low to high. Low is the dark
 * end, which stays close to the dark surface. Two scales in one view take
 * the two different hues, so nobody reads them as one scale.
 */
export const RAMPS = {
  first: ["#0e3d7e", "#338ced", "#cce3fd"],
  second: ["#7a2e0b", "#e76624", "#fbd3bd"],
} as const;

const FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif';

export const CHART_TEXT = { color: CHART.muted, fontFamily: FONT, fontSize: 12 } as const;

/** Thin, quiet axes and grid lines. The data is the only loud thing. */
export function axisLook(name?: string) {
  return {
    name,
    nameLocation: "middle" as const,
    nameTextStyle: CHART_TEXT,
    axisLine: { lineStyle: { color: CHART.axis } },
    axisTick: { show: false },
    axisLabel: { ...CHART_TEXT, hideOverlap: true },
    splitLine: { lineStyle: { color: CHART.line, type: "solid" as const } },
  };
}

export function tooltipLook() {
  return {
    backgroundColor: CHART.raised,
    borderColor: CHART.axis,
    borderWidth: 1,
    textStyle: { color: CHART.ink, fontFamily: FONT, fontSize: 12 },
    extraCssText: "box-shadow: none;",
  };
}

/** A dashed line with its name, for a limit, a median or "both are equal". */
export function referenceLineLook() {
  return {
    symbol: "none" as const,
    silent: true,
    lineStyle: { color: CHART.muted, width: 1.5, type: [6, 4] as number[] },
    label: { ...CHART_TEXT, position: "insideEndTop" as const },
  };
}
