// The look of every chart. The colours are the ones of src/index.css, as
// values: a chart is drawn on a canvas, which cannot use CSS classes. Keep
// both files in step.

export const CHART = {
  surface: "#1c1c19",
  land: "#49473e",
  raised: "#282824",
  line: "#42413a",
  axis: "#777469",
  ink: "#f5f0e2",
  muted: "#b8b6a9",
  accent: "#ff8048",
  sunlit: "#ffda70",
  penumbra: "#d3bbab",
  eclipse: "#82c8f4",
  /** For values whose lighting is not known. */
  neutral: "#b8b6a9",
  /** The shade over the part of a map that has night. */
  night: "#050709",
} as const;

/**
 * One-hue ramps for a value on a scale, from low to high. Low is the dark
 * end, which stays close to the dark surface. Two scales in one view take
 * the two different hues, so nobody reads them as one scale.
 */
export const RAMPS = {
  first: ["#20635d", "#59c4ac", "#ddfff5"],
  second: ["#8a4128", "#ff8048", "#fff0cd"],
} as const;

const FONT = '"Martian", monospace';

export const CHART_TEXT = { color: CHART.muted, fontFamily: FONT, fontSize: 12 } as const;

/** Thin, quiet axes and grid lines. The data is the only loud thing. */
export function axisLook(name?: string) {
  return {
    name,
    nameLocation: "middle" as const,
    nameTextStyle: CHART_TEXT,
    axisLine: { lineStyle: { color: CHART.axis } },
    axisTick: { show: true, length: 5, lineStyle: { color: CHART.axis } },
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
    borderRadius: 0,
    transitionDuration: 0,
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
